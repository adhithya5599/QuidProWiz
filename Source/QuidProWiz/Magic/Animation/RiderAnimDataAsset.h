// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"
#include "Engine/DataAsset.h"
#include "RiderAnimDataAsset.generated.h"

class UAnimSequenceBase;

/** A bone and how much of a lean it takes. Weights along a chain add up, so 1.0 in total = the full angle. */
USTRUCT(BlueprintType)
struct FRiderBoneWeight
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider")
	FName Bone;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider", meta = (ClampMin = "0", ClampMax = "1"))
	float Weight = 0.2f;
};

/**
 * The rider's body language on the broom, layered over the piloting animation: leaning into
 * turns and looking where they go, leaning back to climb and forward to dive, tucking low at
 * speed and when boosting, sitting up when braking, and a slow sway when hovering.
 * Angles are in degrees at full effect. Read live, so the gym sliders apply immediately.
 */
UCLASS(BlueprintType)
class QUIDPROWIZ_API URiderAnimDataAsset : public UPrimaryDataAsset
{
	GENERATED_BODY()

public:

	URiderAnimDataAsset();

	/** Base pose the leans are layered on (loops). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Base")
	TObjectPtr<UAnimSequenceBase> PilotingAnimation;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Base", meta = (ClampMin = "0"))
	float PlayRate = 1.f;

	/** Spine chain from hips up; the body lean is spread over these. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Bones", meta = (TitleProperty = "Bone"))
	TArray<FRiderBoneWeight> BodyBones;

	/** Neck and head; the look direction is spread over these. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Bones", meta = (TitleProperty = "Bone"))
	TArray<FRiderBoneWeight> HeadBones;

	/**
	 * Whole-body turning poses (lean in, look in, knees into the turn, the steering hand kept on the
	 * broom), blended in by how hard the broom turns. Built in Blender from the piloting pose
	 * (Tools/Blender/assets/Anim_RiderTurn.py); only the change from the piloting pose is added, so
	 * the piloting loop keeps playing underneath. Leave empty for the procedural lean alone.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Turning")
	TObjectPtr<UAnimSequenceBase> TurnLeftPose;

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Turning")
	TObjectPtr<UAnimSequenceBase> TurnRightPose;

	/** How much of a turning pose shows at a full-rate turn (0..1). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Turning", meta = (ClampMin = "0", ClampMax = "1"))
	float TurnPoseWeight = 1.f;

	/** Body roll into a full-rate turn (on top of the turning pose). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Turning")
	float TurnLean = 20.f;

	/** Shoulders twist toward the turn. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Turning")
	float TurnTwist = 10.f;

	/** Head looks into the turn. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Turning")
	float TurnLook = 25.f;

	/** Lean back at a full climb. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Climbing")
	float ClimbLeanBack = 12.f;

	/** Lean forward at a full dive. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Climbing")
	float DiveLeanForward = 16.f;

	/** Lean forward at cruise speed. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Speed")
	float SpeedTuck = 8.f;

	/** Extra tuck at full boost. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Speed")
	float BoostTuck = 16.f;

	/** Sit up / lean back when braking hard. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Speed")
	float BrakeLeanBack = 12.f;

	/** Deceleration (cm/s^2) that counts as full braking. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Speed", meta = (ClampMin = "1"))
	float FullBrakeDeceleration = 2000.f;

	/** How much of the body's forward/back lean the head undoes to keep looking ahead (0..1). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Look", meta = (ClampMin = "0", ClampMax = "1"))
	float HeadLevelling = 0.7f;

	/** Gentle side-to-side sway while hovering. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Hover")
	float HoverSwayAngle = 3.f;

	/** Sway cycles per second. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Hover", meta = (ClampMin = "0"))
	float HoverSwaySpeed = 0.35f;

	/** How quickly the body follows the motion (higher = snappier). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Feel", meta = (ClampMin = "0"))
	float Responsiveness = 6.f;

	/**
	 * Reaching out, catching the Quaffle and tucking it high and tight against the chest, like a
	 * running back carrying a football. Plays on the arm below GrabArmRoot when the rider takes the
	 * ball, and holds its last frame while carrying.
	 * Built in Blender from the piloting pose (Tools/Blender/assets/Anim_QuaffleGrab.py).
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Quaffle Grab")
	TObjectPtr<UAnimSequenceBase> GrabAnimation;

	/** The grab replaces this bone and everything below it; the rest of the body keeps piloting. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Quaffle Grab")
	FName GrabArmRoot = TEXT("clavicle_l");

	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Quaffle Grab", meta = (ClampMin = "0"))
	float GrabPlayRate = 1.f;

	/** Seconds to hand the arm over to the grab (its first frame is the piloting pose, so this can be short). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Quaffle Grab", meta = (ClampMin = "0"))
	float GrabBlendIn = 0.08f;

	/** Seconds to settle the arm back onto the broom after the ball is thrown or lost. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Rider|Quaffle Grab", meta = (ClampMin = "0"))
	float GrabBlendOut = 0.3f;
};
