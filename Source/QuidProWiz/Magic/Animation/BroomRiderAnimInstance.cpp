// Fill out your copyright notice in the Description page of Project Settings.

#include "BroomRiderAnimInstance.h"
#include "Broom.h"
#include "BroomDataAsset.h"
#include "BroomMovementComponent.h"
#include "Animation/AnimSequenceBase.h"
#include "Animation/AnimationPoseData.h"
#include "Components/SkeletalMeshComponent.h"

// --- Targets ---------------------------------------------------------------------------------

FRiderPoseTargets UBroomRiderAnimInstance::ComputeTargets(const URiderAnimDataAsset& Data, const FRiderMotion& Motion)
{
	FRiderPoseTargets Targets;

	const float Bank = FMath::Clamp(Motion.Bank, -1.f, 1.f);
	const float Climb = FMath::Clamp(Motion.Climb, -1.f, 1.f);
	const float Cruise = FMath::Clamp(Motion.SpeedFraction, 0.f, 1.f);

	// Hover sway fades out as the broom picks up speed.
	const float Sway = Data.HoverSwayAngle * (1.f - Cruise)
		* FMath::Sin(2.f * UE_PI * Data.HoverSwaySpeed * Motion.Time);

	// Forward/back: lean back to climb, forward to dive, tuck with speed and boost, sit up to brake.
	const float ClimbPitch = Climb >= 0.f ? Climb * Data.ClimbLeanBack : Climb * Data.DiveLeanForward;
	const float BodyPitch = ClimbPitch
		- Cruise * Data.SpeedTuck
		- FMath::Clamp(Motion.BoostFraction, 0.f, 1.f) * Data.BoostTuck
		+ FMath::Clamp(Motion.BrakeFraction, 0.f, 1.f) * Data.BrakeLeanBack;

	Targets.Body = FRotator(BodyPitch, Bank * Data.TurnTwist, Bank * Data.TurnLean + Sway);

	// Look into the turn, and keep the eyes roughly level as the body leans.
	Targets.Head = FRotator(-BodyPitch * Data.HeadLevelling, Bank * Data.TurnLook,
		-Targets.Body.Roll * Data.HeadLevelling * 0.5f);

	return Targets;
}

void UBroomRiderAnimInstance::AdvanceGrab(const URiderAnimDataAsset& Data, float GrabLength, bool bHolding,
	float DeltaSeconds, FRiderGrab& Grab)
{
	if (bHolding && !Grab.bHolding)
	{
		Grab.Time = 0.f; // every catch starts from the reach
	}
	Grab.bHolding = bHolding;

	if (bHolding)
	{
		Grab.Time = FMath::Min(Grab.Time + DeltaSeconds * FMath::Max(Data.GrabPlayRate, 0.f), FMath::Max(GrabLength, 0.f));
	}

	const float Target = bHolding ? 1.f : 0.f;
	const float BlendTime = bHolding ? Data.GrabBlendIn : Data.GrabBlendOut;
	Grab.Weight = BlendTime > UE_SMALL_NUMBER
		? FMath::FInterpConstantTo(Grab.Weight, Target, DeltaSeconds, 1.f / BlendTime)
		: Target;
}

float UBroomRiderAnimInstance::ComputeTurnBlend(const URiderAnimDataAsset& Data, float Bank)
{
	return FMath::Clamp(Bank, -1.f, 1.f) * FMath::Clamp(Data.TurnPoseWeight, 0.f, 1.f);
}

// --- Game thread -----------------------------------------------------------------------------

const URiderAnimDataAsset& UBroomRiderAnimInstance::GetData() const
{
	const ABroom* Broom = GetBroom();
	const URiderAnimDataAsset* Data = Broom ? Broom->GetRiderAnimData() : nullptr;
	return Data ? *Data : *GetDefault<URiderAnimDataAsset>();
}

ABroom* UBroomRiderAnimInstance::GetBroom() const
{
	return Cast<ABroom>(GetOwningActor());
}

void UBroomRiderAnimInstance::NativeUpdateAnimation(float DeltaSeconds)
{
	Super::NativeUpdateAnimation(DeltaSeconds);

	const URiderAnimDataAsset& Data = GetData();
	const ABroom* Broom = GetBroom();
	ElapsedTime += DeltaSeconds;

	if (const USkeletalMeshComponent* Mesh = GetSkelMeshComponent())
	{
		MeshInBroom = Mesh->GetRelativeRotation().Quaternion();
	}

	FRiderMotion Motion;
	Motion.Time = ElapsedTime;

	if (Broom && DeltaSeconds > 0.f)
	{
		const UBroomMovementComponent* Movement = Broom->GetBroomMovement();
		const UBroomDataAsset* BroomData = Broom->GetBroomData();
		const float Cruise = Movement ? FMath::Max(Movement->GetCruiseSpeed(), 1.f) : 1.f;
		const float BoostTop = Cruise * (BroomData ? FMath::Max(BroomData->SpeedBoostMultiplier, 1.f) : 1.f);
		const float Speed = Broom->GetCurrentSpeed();

		Motion.Bank = Broom->GetBankAmount();
		Motion.Climb = Broom->GetClimbAmount();
		Motion.SpeedFraction = Speed / Cruise;
		Motion.BoostFraction = BoostTop > Cruise ? (Speed - Cruise) / (BoostTop - Cruise) : 0.f;

		// Braking: how quickly speed is falling, smoothed so single frames don't twitch.
		const float Deceleration = (LastSpeed - Speed) / DeltaSeconds;
		const float BrakeTarget = FMath::Clamp(Deceleration / Data.FullBrakeDeceleration, 0.f, 1.f);
		SmoothedBrake = FMath::FInterpTo(SmoothedBrake, BrakeTarget, DeltaSeconds, 4.f);
		Motion.BrakeFraction = SmoothedBrake;
		LastSpeed = Speed;
	}

	const FRiderPoseTargets Targets = ComputeTargets(Data, Motion);
	BodyLean = FMath::RInterpTo(BodyLean, Targets.Body, DeltaSeconds, Data.Responsiveness);
	HeadLean = FMath::RInterpTo(HeadLean, Targets.Head, DeltaSeconds, Data.Responsiveness);
	TurnBlend = FMath::FInterpTo(TurnBlend, ComputeTurnBlend(Data, Motion.Bank), DeltaSeconds, Data.Responsiveness);

	// HeldQuaffle replicates, so remote riders reach for the ball too.
	const float GrabLength = Data.GrabAnimation ? Data.GrabAnimation->GetPlayLength() : 0.f;
	AdvanceGrab(Data, GrabLength, Broom && Broom->IsHoldingQuaffle() && Data.GrabAnimation, DeltaSeconds, Grab);
}

FAnimInstanceProxy* UBroomRiderAnimInstance::CreateAnimInstanceProxy()
{
	return new FBroomRiderAnimInstanceProxy(this);
}

void UBroomRiderAnimInstance::DestroyAnimInstanceProxy(FAnimInstanceProxy* InProxy)
{
	delete InProxy;
}

// --- Worker thread ---------------------------------------------------------------------------

void FBroomRiderAnimInstanceProxy::PreUpdate(UAnimInstance* InAnimInstance, float DeltaSeconds)
{
	FAnimInstanceProxy::PreUpdate(InAnimInstance, DeltaSeconds);

	// Copy everything the worker needs while on the game thread.
	if (const UBroomRiderAnimInstance* Rider = Cast<UBroomRiderAnimInstance>(InAnimInstance))
	{
		const URiderAnimDataAsset& Data = Rider->GetData();
		Animation = Data.PilotingAnimation;
		PlayRate = Data.PlayRate;
		BodyBones = Data.BodyBones;
		HeadBones = Data.HeadBones;
		BodyLean = Rider->BodyLean;
		HeadLean = Rider->HeadLean;
		MeshInBroom = Rider->MeshInBroom;
		GrabAnimation = Data.GrabAnimation;
		GrabArmRoot = Data.GrabArmRoot;
		Grab = Rider->Grab;
		TurnLeftPose = Data.TurnLeftPose;
		TurnRightPose = Data.TurnRightPose;
		TurnBlend = Rider->TurnBlend;
	}
}

void FBroomRiderAnimInstanceProxy::Update(float DeltaSeconds)
{
	FAnimInstanceProxy::Update(DeltaSeconds);

	if (Animation)
	{
		const double Length = FMath::Max<double>(Animation->GetPlayLength(), UE_SMALL_NUMBER);
		AnimTime = FMath::Fmod(AnimTime + DeltaSeconds * PlayRate, Length);
	}
}

bool FBroomRiderAnimInstanceProxy::Evaluate(FPoseContext& Output)
{
	if (Animation)
	{
		FAnimationPoseData PoseData(Output);
		Animation->GetAnimationPose(PoseData, FAnimExtractContext(AnimTime, false));
	}
	else
	{
		Output.ResetToRefPose();
	}

	ApplyTurn(Output);
	ApplyGrab(Output);
	ApplyLean(Output.Pose, BodyBones, BodyLean);
	ApplyLean(Output.Pose, HeadBones, HeadLean);
	return true; // pose produced in C++; no anim graph needed
}

void FBroomRiderAnimInstanceProxy::ApplyTurn(FPoseContext& Output) const
{
	const float Weight = FMath::Abs(TurnBlend);
	const UAnimSequenceBase* TurnPose = TurnBlend >= 0.f ? TurnRightPose.Get() : TurnLeftPose.Get();
	if (!TurnPose || !Animation || Weight <= UE_KINDA_SMALL_NUMBER) return;

	// The turning pose was built from the piloting loop's first frame: add only what it changes.
	FPoseContext Turn(Output);
	FAnimationPoseData TurnData(Turn);
	TurnPose->GetAnimationPose(TurnData, FAnimExtractContext(0.0, false));

	FPoseContext Base(Output);
	FAnimationPoseData BaseData(Base);
	Animation->GetAnimationPose(BaseData, FAnimExtractContext(0.0, false));

	for (FCompactPoseBoneIndex Bone : Output.Pose.ForEachBoneIndex())
	{
		const FTransform& From = Base.Pose[Bone];
		const FTransform& To = Turn.Pose[Bone];
		const FQuat Delta = To.GetRotation() * From.GetRotation().Inverse();
		FTransform& Local = Output.Pose[Bone];
		Local.SetRotation((FQuat::Slerp(FQuat::Identity, Delta, Weight) * Local.GetRotation()).GetNormalized());
		Local.AddToTranslation((To.GetTranslation() - From.GetTranslation()) * Weight);
	}
}

void FBroomRiderAnimInstanceProxy::ApplyGrab(FPoseContext& Output) const
{
	if (!GrabAnimation || Grab.Weight <= UE_KINDA_SMALL_NUMBER) return;

	const FBoneContainer& Container = Output.Pose.GetBoneContainer();
	const int32 RootMeshIndex = Container.GetPoseBoneIndexForBoneName(GrabArmRoot);
	if (RootMeshIndex == INDEX_NONE) return;
	const FCompactPoseBoneIndex ArmRoot = Container.MakeCompactPoseIndex(FMeshPoseBoneIndex(RootMeshIndex));
	if (ArmRoot == INDEX_NONE) return;

	FPoseContext GrabPose(Output);
	FAnimationPoseData GrabData(GrabPose);
	GrabAnimation->GetAnimationPose(GrabData, FAnimExtractContext(static_cast<double>(Grab.Time), false));

	// Compact indices are parent-first, so one pass marks the whole branch under the arm root.
	const int32 NumBones = Output.Pose.GetNumBones();
	TBitArray<TInlineAllocator<8>> InArm(false, NumBones);
	InArm[ArmRoot.GetInt()] = true;
	for (int32 Index = ArmRoot.GetInt(); Index < NumBones; ++Index)
	{
		const FCompactPoseBoneIndex Bone(Index);
		const FCompactPoseBoneIndex Parent = Container.GetParentBoneIndex(Bone);
		if (Index != ArmRoot.GetInt() && (Parent == INDEX_NONE || !InArm[Parent.GetInt()])) continue;
		InArm[Index] = true;
		Output.Pose[Bone].BlendWith(GrabPose.Pose[Bone], Grab.Weight);
	}
}

void FBroomRiderAnimInstanceProxy::ApplyLean(FCompactPose& Pose, const TArray<FRiderBoneWeight>& Bones, const FRotator& Lean) const
{
	if (Lean.IsNearlyZero(0.01f)) return;

	const FBoneContainer& Container = Pose.GetBoneContainer();

	// Resolve and sort parent-first so each bone sees its parents' new rotations.
	TArray<TPair<FCompactPoseBoneIndex, float>, TInlineAllocator<8>> Resolved;
	for (const FRiderBoneWeight& Entry : Bones)
	{
		const int32 MeshIndex = Container.GetPoseBoneIndexForBoneName(Entry.Bone);
		if (MeshIndex == INDEX_NONE) continue;
		const FCompactPoseBoneIndex Index = Container.MakeCompactPoseIndex(FMeshPoseBoneIndex(MeshIndex));
		if (Index != INDEX_NONE)
		{
			Resolved.Emplace(Index, Entry.Weight);
		}
	}
	Resolved.Sort([](const TPair<FCompactPoseBoneIndex, float>& A, const TPair<FCompactPoseBoneIndex, float>& B)
	{
		return A.Key.GetInt() < B.Key.GetInt();
	});

	const FQuat BroomToMesh = MeshInBroom.Inverse();

	for (const TPair<FCompactPoseBoneIndex, float>& Entry : Resolved)
	{
		// The bone's parent rotation in component space (includes leans already applied above it).
		FQuat ParentRotation = FQuat::Identity;
		for (FCompactPoseBoneIndex Parent = Container.GetParentBoneIndex(Entry.Key); Parent != INDEX_NONE;
			Parent = Container.GetParentBoneIndex(Parent))
		{
			ParentRotation = Pose[Parent].GetRotation() * ParentRotation;
		}

		// This bone's share of the lean, expressed in the mesh's component space.
		const FRotator Share(Lean.Pitch * Entry.Value, Lean.Yaw * Entry.Value, Lean.Roll * Entry.Value);
		const FQuat Delta = BroomToMesh * Share.Quaternion() * MeshInBroom;

		// Rotate the bone in component space about its own pivot; children follow.
		FTransform& Local = Pose[Entry.Key];
		Local.SetRotation((ParentRotation.Inverse() * Delta * ParentRotation * Local.GetRotation()).GetNormalized());
	}
}
