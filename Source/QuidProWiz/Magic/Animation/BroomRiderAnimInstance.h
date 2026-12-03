// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"
#include "Animation/AnimInstance.h"
#include "Animation/AnimInstanceProxy.h"
#include "RiderAnimDataAsset.h"
#include "BroomRiderAnimInstance.generated.h"

class ABroom;
class UAnimSequenceBase;

/** What the broom is doing, as the rider feels it. */
struct FRiderMotion
{
	/** -1 (hard left) .. 1 (hard right). */
	float Bank = 0.f;
	/** -1 (full dive) .. 1 (full climb). */
	float Climb = 0.f;
	/** Speed as a fraction of cruise speed (0 = hovering, 1 = cruising). */
	float SpeedFraction = 0.f;
	/** 0..1 how far into the boosted speed range. */
	float BoostFraction = 0.f;
	/** 0..1 how hard the broom is braking. */
	float BrakeFraction = 0.f;
	/** Seconds, for the hover sway. */
	float Time = 0.f;
};

/** Target leans in the broom's frame (X forward, Y right, Z up), in degrees. */
struct FRiderPoseTargets
{
	FRotator Body = FRotator::ZeroRotator;
	FRotator Head = FRotator::ZeroRotator;
};

/** Where the arm is in the Quaffle grab. */
struct FRiderGrab
{
	/** Seconds into the grab animation (held at the end while carrying, and while letting go). */
	float Time = 0.f;
	/** 0 = the piloting arm, 1 = the grab arm. */
	float Weight = 0.f;
	bool bHolding = false;
};

/** Plays the base animation and layers the leans on top. Runs on the animation worker thread. */
struct FBroomRiderAnimInstanceProxy : public FAnimInstanceProxy
{
	FBroomRiderAnimInstanceProxy() = default;
	explicit FBroomRiderAnimInstanceProxy(UAnimInstance* InAnimInstance) : FAnimInstanceProxy(InAnimInstance) {}

	virtual void PreUpdate(UAnimInstance* InAnimInstance, float DeltaSeconds) override;
	virtual void Update(float DeltaSeconds) override;
	virtual bool Evaluate(FPoseContext& Output) override;

private:

	TObjectPtr<UAnimSequenceBase> Animation = nullptr;
	float PlayRate = 1.f;
	double AnimTime = 0.0;

	TArray<FRiderBoneWeight> BodyBones;
	TArray<FRiderBoneWeight> HeadBones;
	FRotator BodyLean = FRotator::ZeroRotator;
	FRotator HeadLean = FRotator::ZeroRotator;

	/** Rotation of the rider mesh within the broom's frame (the mannequin faces +Y). */
	FQuat MeshInBroom = FQuat::Identity;

	TObjectPtr<UAnimSequenceBase> GrabAnimation = nullptr;
	FName GrabArmRoot;
	FRiderGrab Grab;

	TObjectPtr<UAnimSequenceBase> TurnLeftPose = nullptr;
	TObjectPtr<UAnimSequenceBase> TurnRightPose = nullptr;
	float TurnBlend = 0.f;

	/**
	 * Adds the turning pose's change from the piloting pose it was built on (both sampled at their
	 * first frame), scaled by |TurnBlend|: left below zero, right above.
	 */
	void ApplyTurn(FPoseContext& Output) const;

	/** Blends the grab animation over the arm branch, in local space, so the arm follows the body. */
	void ApplyGrab(FPoseContext& Output) const;
	void ApplyLean(FCompactPose& Pose, const TArray<FRiderBoneWeight>& Bones, const FRotator& Lean) const;
};

/**
 * The rider's animation, entirely in C++: the piloting loop plus procedural body language
 * driven by the broom's motion (bank, climb/dive, speed, boost, braking). Assign this class as
 * the rider mesh's anim class; tuning comes from the broom's URiderAnimDataAsset.
 *
 * The inputs are derived from observed motion, so every machine animates remote riders the
 * same way without extra replication.
 */
UCLASS(Transient)
class QUIDPROWIZ_API UBroomRiderAnimInstance : public UAnimInstance
{
	GENERATED_BODY()

public:

	/** The leans for a given motion and tuning (pure; used by the anim update and by tests). */
	static FRiderPoseTargets ComputeTargets(const URiderAnimDataAsset& Data, const FRiderMotion& Motion);

	/**
	 * Steps the grab (pure; used by the anim update and by tests). Taking the ball starts the
	 * animation from the top and blends it in; letting go freezes it and blends back to piloting.
	 */
	static void AdvanceGrab(const URiderAnimDataAsset& Data, float GrabLength, bool bHolding, float DeltaSeconds, FRiderGrab& Grab);

	/** How much turning pose to show, -1 (full left) .. 1 (full right), for a broom bank amount (pure). */
	static float ComputeTurnBlend(const URiderAnimDataAsset& Data, float Bank);

	const URiderAnimDataAsset& GetData() const;
	float GetTurnBlend() const { return TurnBlend; }
	const FRotator& GetBodyLean() const { return BodyLean; }
	const FRotator& GetHeadLean() const { return HeadLean; }
	FQuat GetMeshInBroom() const { return MeshInBroom; }
	const FRiderGrab& GetGrab() const { return Grab; }

protected:

	virtual void NativeUpdateAnimation(float DeltaSeconds) override;
	virtual FAnimInstanceProxy* CreateAnimInstanceProxy() override;
	virtual void DestroyAnimInstanceProxy(FAnimInstanceProxy* InProxy) override;

private:

	friend struct FBroomRiderAnimInstanceProxy;

	FRotator BodyLean = FRotator::ZeroRotator;
	FRotator HeadLean = FRotator::ZeroRotator;
	FQuat MeshInBroom = FQuat::Identity;
	FRiderGrab Grab;
	float TurnBlend = 0.f;
	float LastSpeed = 0.f;
	float SmoothedBrake = 0.f;
	float ElapsedTime = 0.f;

	ABroom* GetBroom() const;
};
