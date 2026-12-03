// Copyright Epic Games, Inc. All Rights Reserved.

#include "Misc/AutomationTest.h"
#include "QuidditchTestWorld.h"
#include "Broom.h"
#include "BroomDataAsset.h"
#include "Quaffle.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "BroomRiderAnimInstance.h"
#include "RiderAnimDataAsset.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Animation/AnimSequenceBase.h"

#if WITH_DEV_AUTOMATION_TESTS

BEGIN_DEFINE_SPEC(FQuidditchBroomSpec, "QuidProWiz.Broom",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::ProductFilter)
	TUniquePtr<FQuidditchTestWorld> TestWorld;
	ABroom* Broom = nullptr;
	const UBroomDataAsset* Defaults = nullptr;

	float MaxSpeed() const { return Broom->GetCurrentMaxSpeed(); }

	/** Holds the given inputs every frame for Seconds. */
	void FlyFor(float Seconds, float Forward, float Turn = 0.f)
	{
		ABroom* LocalBroom = Broom;
		TestWorld->TickUntil(Seconds, [LocalBroom, Forward, Turn]()
		{
			LocalBroom->PerformMove(Forward);
			LocalBroom->PerformTurn(Turn);
			return false;
		});
	}

	/** Points the broom's aim (its controller's rotation), like moving the mouse. */
	void Aim(const FRotator& Rotation) const
	{
		Broom->GetController()->SetControlRotation(Rotation);
	}

	/** Angle in degrees between the flight direction and Direction. */
	float FlightAngleTo(const FVector& Direction) const
	{
		const FVector Velocity = Broom->GetVelocity().GetSafeNormal();
		return FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(FVector::DotProduct(Velocity, Direction.GetSafeNormal()), -1.f, 1.f)));
	}
END_DEFINE_SPEC(FQuidditchBroomSpec)

void FQuidditchBroomSpec::Define()
{
	BeforeEach([this]()
	{
		TestWorld = MakeUnique<FQuidditchTestWorld>();
		Broom = TestWorld->SpawnBroom(FVector::ZeroVector);
		Defaults = GetDefault<UBroomDataAsset>();
	});

	AfterEach([this]()
	{
		Broom = nullptr;
		TestWorld.Reset();
	});

	Describe("Speed", [this]()
	{
		It("flies at the data asset speed by default", [this]()
		{
			TestEqual(TEXT("Max speed"), MaxSpeed(), Defaults->Speed);
		});

		It("multiplies speed while boosting", [this]()
		{
			Broom->PerformSpeedBoost(true);
			TestEqual(TEXT("Boosted"), MaxSpeed(), Defaults->Speed * Defaults->SpeedBoostMultiplier);

			Broom->PerformSpeedBoost(false);
			TestEqual(TEXT("Back to normal"), MaxSpeed(), Defaults->Speed);
		});

		It("keeps stun in charge even when boost is pressed or released", [this]()
		{
			constexpr float StunMultiplier = 0.2f;
			Broom->ApplyStun(5.f, StunMultiplier);
			TestEqual(TEXT("Stunned"), MaxSpeed(), Defaults->Speed * StunMultiplier);

			Broom->PerformSpeedBoost(true);
			TestEqual(TEXT("Boost while stunned stays scaled"), MaxSpeed(),
				Defaults->Speed * Defaults->SpeedBoostMultiplier * StunMultiplier);

			Broom->PerformSpeedBoost(false);
			TestEqual(TEXT("Releasing boost doesn't clear stun"), MaxSpeed(), Defaults->Speed * StunMultiplier);

			Broom->RecoverFromStun();
			TestEqual(TEXT("Recovered"), MaxSpeed(), Defaults->Speed);
		});

		It("uses the AI speed override as its base speed", [this]()
		{
			Broom->SetSpeedOverride(800.f);
			TestEqual(TEXT("Override"), MaxSpeed(), 800.f);

			Broom->SetSpeedOverride(0.f);
			TestEqual(TEXT("Override cleared"), MaxSpeed(), Defaults->Speed);
		});
	});

	Describe("Flight (Character Movement, flying mode)", [this]()
	{
		BeforeEach([this]() { TestWorld->Possess(Broom); });

		It("flies forward under input without exceeding its speed limit", [this]()
		{
			FlyFor(1.f, 1.f);

			TestTrue(TEXT("Moved forward"), Broom->GetActorLocation().X > 300.f);
			TestTrue(TEXT("Within the speed limit"), Broom->GetCurrentSpeed() <= MaxSpeed() + 1.f);
		});

		It("covers more ground while boosting", [this]()
		{
			FlyFor(1.f, 1.f);
			const float NormalDistance = Broom->GetActorLocation().X;

			Broom->SetActorLocation(FVector::ZeroVector);
			Broom->GetCharacterMovement()->StopMovementImmediately();
			Broom->PerformSpeedBoost(true);
			FlyFor(1.f, 1.f);

			AddInfo(FString::Printf(TEXT("Normal %.0f vs boosted %.0f units in 1s"), NormalDistance, Broom->GetActorLocation().X));
			TestTrue(TEXT("Boosted flight goes further"), Broom->GetActorLocation().X > NormalDistance * 1.5f);
		});

		It("flies where it is aimed, climbing when aimed up", [this]()
		{
			const FRotator UpAndRight(30.f, 90.f, 0.f);
			Aim(UpAndRight);
			FlyFor(1.5f, 1.f);

			AddInfo(FString::Printf(TEXT("Flight is %.1f degrees off the aim"), FlightAngleTo(UpAndRight.Vector())));
			TestTrue(TEXT("Flying along the aim"), FlightAngleTo(UpAndRight.Vector()) < 3.f);
			TestTrue(TEXT("Climbed"), Broom->GetActorLocation().Z > 300.f);
			TestTrue(TEXT("Went right (+Y)"), Broom->GetActorLocation().Y > 500.f);
			TestTrue(TEXT("Faces its direction of travel"), FMath::Abs(FMath::FindDeltaAngleDegrees(Broom->GetActorRotation().Yaw, 90.f)) < 5.f);
		});

		It("carves a turn and keeps its momentum instead of snapping", [this]()
		{
			FlyFor(2.f, 1.f); // up to speed along +X
			const float CruiseSpeed = Broom->GetCurrentSpeed();

			Aim(FRotator(0.f, 90.f, 0.f));
			FlyFor(0.1f, 1.f);
			const float EarlyAngle = FlightAngleTo(FVector::RightVector);
			TestTrue(TEXT("Still mid-turn after 0.1s (no snap)"), EarlyAngle > 60.f);

			FlyFor(1.f, 1.f);
			AddInfo(FString::Printf(TEXT("Angle to the new heading: %.1f after 0.1s, %.1f after 1.1s; speed %.0f -> %.0f"),
				EarlyAngle, FlightAngleTo(FVector::RightVector), CruiseSpeed, Broom->GetCurrentSpeed()));
			TestTrue(TEXT("Completed the turn within about a second"), FlightAngleTo(FVector::RightVector) < 3.f);
			TestTrue(TEXT("Kept its speed through the turn"), Broom->GetCurrentSpeed() > CruiseSpeed * 0.95f);
		});

		It("turns the aim with the keyboard at the data asset's turn speed, ramping in", [this]()
		{
			Broom->GetBroomData()->TurnSpeed = 120.f;
			FlyFor(0.05f, 0.f, 1.f);
			const float EarlyYaw = Broom->GetController()->GetControlRotation().Yaw;
			FlyFor(0.95f, 0.f, 1.f);
			const float Yaw = FRotator::NormalizeAxis(Broom->GetController()->GetControlRotation().Yaw);

			AddInfo(FString::Printf(TEXT("Aim yaw after 0.05s: %.1f, after 1s: %.1f"), EarlyYaw, Yaw));
			TestTrue(TEXT("Ramps in rather than jumping"), EarlyYaw < 120.f * 0.05f);
			TestTrue(TEXT("Turned close to 120 degrees in a second"), Yaw > 95.f && Yaw < 125.f);
		});

		It("coasts gently with no throttle and brakes hard when pulled back", [this]()
		{
			FlyFor(2.f, 1.f);
			const float Cruise = Broom->GetCurrentSpeed();

			FlyFor(0.5f, 0.f);
			const float Coasting = Broom->GetCurrentSpeed();

			Broom->GetCharacterMovement()->Velocity = FVector(Cruise, 0.f, 0.f);
			FlyFor(0.5f, -1.f);
			const float Braking = Broom->GetCurrentSpeed();

			AddInfo(FString::Printf(TEXT("From %.0f: coasting %.0f, braking %.0f after 0.5s"), Cruise, Coasting, Braking));
			TestTrue(TEXT("Coasting keeps most of the speed"), Coasting > Cruise * 0.6f);
			TestTrue(TEXT("Braking slows much faster"), Braking < Coasting * 0.5f);
			TestTrue(TEXT("Braking doesn't spin the broom round"), FMath::Abs(Broom->GetActorRotation().Yaw) < 5.f);
		});

		It("banks into turns", [this]()
		{
			FlyFor(1.5f, 1.f);
			Aim(FRotator(0.f, 90.f, 0.f));
			FlyFor(0.3f, 1.f);

			const float Roll = Broom->GetVisualPivot()->GetRelativeRotation().Roll;
			AddInfo(FString::Printf(TEXT("Bank while turning right: %.1f degrees"), Roll));
			TestTrue(TEXT("Leaning into a right turn"), Roll > 10.f);
		});

		It("keeps its course during free look", [this]()
		{
			FlyFor(1.f, 1.f);
			Broom->PerformFreeLook(true);
			Aim(FRotator(0.f, 120.f, 0.f)); // look over the shoulder
			FlyFor(1.f, 1.f);

			TestTrue(TEXT("Still flying along +X"), FlightAngleTo(FVector::ForwardVector) < 3.f);

			Broom->PerformFreeLook(false);
			FlyFor(1.f, 1.f);
			TestTrue(TEXT("Camera swung back behind the broom"),
				FMath::Abs(FMath::FindDeltaAngleDegrees(Broom->GetController()->GetControlRotation().Yaw, 0.f)) < 5.f);
		});

		It("turns to face where the rider looks while hovering", [this]()
		{
			Aim(FRotator(0.f, 120.f, 0.f));
			TestWorld->Tick(1.f);

			const float Yaw = Broom->GetActorRotation().Yaw;
			AddInfo(FString::Printf(TEXT("Hovering broom yaw after looking to 120: %.1f"), Yaw));
			TestTrue(TEXT("Faces the look direction"), FMath::Abs(FMath::FindDeltaAngleDegrees(Yaw, 120.f)) < 3.f);
			TestTrue(TEXT("Didn't move"), Broom->GetActorLocation().Size() < 1.f);
		});

		It("doesn't fly while stunned", [this]()
		{
			Broom->ApplyStun(5.f, 0.f);
			FlyFor(1.f, 1.f);

			TestTrue(TEXT("Stayed put"), Broom->GetActorLocation().Size() < 1.f);
		});
	});

	Describe("Steering cone (the camera looks around freely, forward stays forward)", [this]()
	{
		It("steers with the camera inside the cone and only looks past it", [this]()
		{
			TestTrue(TEXT("40 degrees off the heading steers"), ABroom::IsCameraSteering(40.f, 0.f, 90.f, true));
			TestTrue(TEXT("Right at the edge still steers"), ABroom::IsCameraSteering(-90.f, 0.f, 90.f, true));
			TestFalse(TEXT("Past the edge only looks"), ABroom::IsCameraSteering(120.f, 0.f, 90.f, true));
			// Looking straight back at the rider's face is the case that used to turn W into "back".
			TestFalse(TEXT("Looking at the rider's face doesn't steer"), ABroom::IsCameraSteering(180.f, 0.f, 90.f, true));
		});

		It("has to come back well inside the cone to steer again", [this]()
		{
			TestFalse(TEXT("Just back inside the edge: still looking around"), ABroom::IsCameraSteering(85.f, 0.f, 90.f, false));
			TestTrue(TEXT("Well inside: steering again"), ABroom::IsCameraSteering(60.f, 0.f, 90.f, false));
		});

		It("measures the cone from the heading across the +/-180 wrap", [this]()
		{
			TestTrue(TEXT("Heading 170, camera -170 is 20 degrees right"), ABroom::IsCameraSteering(-170.f, 170.f, 90.f, true));
			TestFalse(TEXT("Heading 170, camera 0 is 170 degrees off"), ABroom::IsCameraSteering(0.f, 170.f, 90.f, true));
		});

		It("always steers at 180, and the default cone leaves the camera free to look at the rider", [this]()
		{
			TestTrue(TEXT("Unlimited"), ABroom::IsCameraSteering(179.f, 0.f, 180.f, false));
			TestTrue(TEXT("Default cone is narrower than looking back"), Defaults->CameraSteeringCone < 180.f);
		});

		It("lets AI brooms turn to face any way while hovering", [this]()
		{
			TestWorld->Possess(Broom);
			Aim(FRotator(0.f, 150.f, 0.f));
			TestWorld->Tick(1.f);
			TestTrue(TEXT("AI broom turned round to 150"),
				FMath::Abs(FMath::FindDeltaAngleDegrees(Broom->GetActorRotation().Yaw, 150.f)) < 3.f);
		});
	});

	Describe("Camera", [this]()
	{
		It("sits close behind the rider and doesn't trail far at speed", [this]()
		{
			TestTrue(TEXT("Close when still"), Defaults->CameraDistance <= 300.f);
			TestTrue(TEXT("Still close at top speed"), Defaults->CameraDistanceAtSpeed <= 400.f);
			TestTrue(TEXT("Lag can't pull it far back"), Defaults->CameraLagMaxDistance <= 150.f);
		});
	});

	Describe("Rider body language", [this]()
	{
		It("leans into turns and looks where it is going", [this]()
		{
			const URiderAnimDataAsset& Data = *GetDefault<URiderAnimDataAsset>();
			FRiderMotion Right;
			Right.Bank = 1.f;
			Right.SpeedFraction = 1.f;
			const FRiderPoseTargets Targets = UBroomRiderAnimInstance::ComputeTargets(Data, Right);

			TestTrue(TEXT("Body rolls right"), Targets.Body.Roll > 10.f);
			TestTrue(TEXT("Head looks right"), Targets.Head.Yaw > 10.f);

			FRiderMotion Left = Right;
			Left.Bank = -1.f;
			TestTrue(TEXT("Mirrors for a left turn"), UBroomRiderAnimInstance::ComputeTargets(Data, Left).Body.Roll < -10.f);
		});

		It("leans back to climb, forward to dive, tucks at boost and sits up to brake", [this]()
		{
			const URiderAnimDataAsset& Data = *GetDefault<URiderAnimDataAsset>();
			FRiderMotion Cruise;
			Cruise.SpeedFraction = 1.f;
			const float CruisePitch = UBroomRiderAnimInstance::ComputeTargets(Data, Cruise).Body.Pitch;

			FRiderMotion Climb = Cruise;   Climb.Climb = 1.f;
			FRiderMotion Dive = Cruise;    Dive.Climb = -1.f;
			FRiderMotion Boost = Cruise;   Boost.BoostFraction = 1.f;
			FRiderMotion Brake = Cruise;   Brake.BrakeFraction = 1.f;

			TestTrue(TEXT("Climbing leans back"), UBroomRiderAnimInstance::ComputeTargets(Data, Climb).Body.Pitch > CruisePitch + 5.f);
			TestTrue(TEXT("Diving leans forward"), UBroomRiderAnimInstance::ComputeTargets(Data, Dive).Body.Pitch < CruisePitch - 5.f);
			TestTrue(TEXT("Boosting tucks low"), UBroomRiderAnimInstance::ComputeTargets(Data, Boost).Body.Pitch < CruisePitch - 5.f);
			TestTrue(TEXT("Braking sits up"), UBroomRiderAnimInstance::ComputeTargets(Data, Brake).Body.Pitch > CruisePitch + 5.f);
			TestTrue(TEXT("Head stays roughly level while tucked"),
				UBroomRiderAnimInstance::ComputeTargets(Data, Boost).Head.Pitch > 0.f);
		});

		It("bends the real mannequin into a right turn", [this]()
		{
			USkeletalMesh* Manny = LoadObject<USkeletalMesh>(nullptr, TEXT("/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple.SKM_Manny_Simple"));
			UAnimSequenceBase* Piloting = LoadObject<UAnimSequenceBase>(nullptr, TEXT("/Game/Quidditch/Animations/Piloting/Anim_Piloting.Anim_Piloting"));
			if (!TestNotNull(TEXT("Mannequin"), Manny) || !TestNotNull(TEXT("Piloting animation"), Piloting)) return;

			URiderAnimDataAsset* RiderData = NewObject<URiderAnimDataAsset>();
			RiderData->PilotingAnimation = Piloting;
			FQuidditchTestWorld::SetObjectProperty(Broom, TEXT("RiderAnimData"), RiderData);

			USkeletalMeshComponent* Rider = Broom->GetRiderMesh();
			Rider->SetRelativeRotation(FRotator(0.f, -90.f, 0.f)); // as in BP_Broom: the mannequin faces +Y
			Rider->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
			Rider->SetSkeletalMeshAsset(Manny);
			Rider->SetAnimInstanceClass(UBroomRiderAnimInstance::StaticClass());
			TestWorld->Possess(Broom);

			// Head relative to the hips, in the broom's leaning frame (so only the rider's own lean counts).
			auto HeadOffsetRight = [this, Rider]()
			{
				const FVector Offset = Rider->GetBoneLocation(TEXT("head")) - Rider->GetBoneLocation(TEXT("pelvis"));
				return Broom->GetVisualPivot()->GetComponentTransform().InverseTransformVectorNoScale(Offset).Y;
			};

			FlyFor(2.f, 1.f);
			const float Straight = HeadOffsetRight();

			Aim(FRotator(0.f, 90.f, 0.f));
			FlyFor(0.4f, 1.f);
			const float Turning = HeadOffsetRight();

			AddInfo(FString::Printf(TEXT("Head offset to the right of the hips: %.1f cm straight, %.1f cm turning right"), Straight, Turning));
			TestTrue(TEXT("Leaning into the turn"), Turning > Straight + 5.f);
		});

		It("blends the turning pose in by how hard the broom turns", [this]()
		{
			URiderAnimDataAsset* Data = NewObject<URiderAnimDataAsset>();
			TestEqual(TEXT("Straight: none"), UBroomRiderAnimInstance::ComputeTurnBlend(*Data, 0.f), 0.f);
			TestEqual(TEXT("Half a right turn: half the right pose"), UBroomRiderAnimInstance::ComputeTurnBlend(*Data, 0.5f), 0.5f);
			TestEqual(TEXT("Full left turn: all of the left pose"), UBroomRiderAnimInstance::ComputeTurnBlend(*Data, -1.f), -1.f);
			TestEqual(TEXT("Never past a full turn"), UBroomRiderAnimInstance::ComputeTurnBlend(*Data, 3.f), 1.f);
			Data->TurnPoseWeight = 0.f;
			TestEqual(TEXT("Weight 0 turns the poses off"), UBroomRiderAnimInstance::ComputeTurnBlend(*Data, 1.f), 0.f);
		});

		It("turns the real mannequin with the Blender turning poses, steering hand kept on the broom", [this]()
		{
			USkeletalMesh* Manny = LoadObject<USkeletalMesh>(nullptr, TEXT("/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple.SKM_Manny_Simple"));
			UAnimSequenceBase* Piloting = LoadObject<UAnimSequenceBase>(nullptr, TEXT("/Game/Quidditch/Animations/Piloting/Anim_Piloting.Anim_Piloting"));
			UAnimSequenceBase* Left = LoadObject<UAnimSequenceBase>(nullptr, TEXT("/Game/Quidditch/Animations/Rider/Anim_RiderTurnLeft.Anim_RiderTurnLeft"));
			UAnimSequenceBase* Right = LoadObject<UAnimSequenceBase>(nullptr, TEXT("/Game/Quidditch/Animations/Rider/Anim_RiderTurnRight.Anim_RiderTurnRight"));
			if (!TestNotNull(TEXT("Mannequin"), Manny) || !TestNotNull(TEXT("Piloting animation"), Piloting)
				|| !TestNotNull(TEXT("Turn left pose"), Left) || !TestNotNull(TEXT("Turn right pose"), Right)) return;

			// Poses only: no procedural turn lean, so whatever moves comes from the Blender poses.
			URiderAnimDataAsset* RiderData = NewObject<URiderAnimDataAsset>();
			RiderData->PilotingAnimation = Piloting;
			RiderData->TurnLeftPose = Left;
			RiderData->TurnRightPose = Right;
			RiderData->TurnLean = 0.f;
			RiderData->TurnTwist = 0.f;
			RiderData->TurnLook = 0.f;
			FQuidditchTestWorld::SetObjectProperty(Broom, TEXT("RiderAnimData"), RiderData);

			USkeletalMeshComponent* Rider = Broom->GetRiderMesh();
			Rider->SetRelativeRotation(FRotator(0.f, -90.f, 0.f));
			Rider->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
			Rider->SetSkeletalMeshAsset(Manny);
			Rider->SetAnimInstanceClass(UBroomRiderAnimInstance::StaticClass());
			TestWorld->Possess(Broom);

			// In the broom's leaning frame, relative to the hips: Y is the rider's right.
			auto OffsetFromHips = [this, Rider](const TCHAR* Bone)
			{
				const FVector Offset = Rider->GetBoneLocation(Bone) - Rider->GetBoneLocation(TEXT("pelvis"));
				return Broom->GetVisualPivot()->GetComponentTransform().InverseTransformVectorNoScale(Offset);
			};

			FlyFor(2.f, 1.f);
			const FVector HeadStraight = OffsetFromHips(TEXT("head"));
			const FVector HandStraight = OffsetFromHips(TEXT("hand_r"));

			Aim(FRotator(0.f, 90.f, 0.f));
			FlyFor(0.4f, 1.f);
			const float TurnBlend = CastChecked<UBroomRiderAnimInstance>(Rider->GetAnimInstance())->GetTurnBlend();
			const FVector HeadRight = OffsetFromHips(TEXT("head"));
			const FVector HandRight = OffsetFromHips(TEXT("hand_r"));

			AddInfo(FString::Printf(TEXT("Turn blend %.2f; head %.1f cm right of the hips straight, %.1f turning right; steering hand moved %.1f cm"),
				TurnBlend, HeadStraight.Y, HeadRight.Y, (HandRight - HandStraight).Size()));
			TestTrue(TEXT("The right pose is blended in"), TurnBlend > 0.3f);
			TestTrue(TEXT("Leaning into the right turn"), HeadRight.Y > HeadStraight.Y + 4.f);
			TestTrue(TEXT("Steering hand stays on the broom (the piloting loop moves it a little)"), (HandRight - HandStraight).Size() < 4.f);

			Aim(FRotator(0.f, -10.f, 0.f));
			FlyFor(0.5f, 1.f);
			const FVector HeadLeft = OffsetFromHips(TEXT("head"));
			AddInfo(FString::Printf(TEXT("Turn blend %.2f turning left; head %.1f cm right of the hips"),
				CastChecked<UBroomRiderAnimInstance>(Rider->GetAnimInstance())->GetTurnBlend(), HeadLeft.Y));
			TestTrue(TEXT("Leaning into the left turn"), HeadLeft.Y < HeadStraight.Y - 4.f);
		});
	});

	Describe("Quaffle grab", [this]()
	{
		It("starts from the reach, holds the last frame while carrying and blends out on release", [this]()
		{
			URiderAnimDataAsset* Data = NewObject<URiderAnimDataAsset>();
			Data->GrabBlendIn = 0.1f;
			Data->GrabBlendOut = 0.3f;
			constexpr float Length = 0.8f;
			FRiderGrab Grab;

			UBroomRiderAnimInstance::AdvanceGrab(*Data, Length, true, 0.05f, Grab);
			TestEqual(TEXT("Starts from the top"), Grab.Time, 0.05f, 0.001f);
			TestEqual(TEXT("Half blended in"), Grab.Weight, 0.5f, 0.01f);

			for (int32 Step = 0; Step < 40; ++Step) UBroomRiderAnimInstance::AdvanceGrab(*Data, Length, true, 0.05f, Grab);
			TestEqual(TEXT("Holds the carry pose"), Grab.Time, Length, 0.001f);
			TestEqual(TEXT("Fully on the arm"), Grab.Weight, 1.f, 0.001f);

			UBroomRiderAnimInstance::AdvanceGrab(*Data, Length, false, 0.15f, Grab);
			TestEqual(TEXT("Frozen while letting go"), Grab.Time, Length, 0.001f);
			TestEqual(TEXT("Halfway back to piloting"), Grab.Weight, 0.5f, 0.01f);
			UBroomRiderAnimInstance::AdvanceGrab(*Data, Length, false, 0.2f, Grab);
			TestEqual(TEXT("Back on the broom"), Grab.Weight, 0.f, 0.001f);

			UBroomRiderAnimInstance::AdvanceGrab(*Data, Length, true, 0.01f, Grab);
			TestEqual(TEXT("The next catch starts from the reach again"), Grab.Time, 0.01f, 0.001f);
		});

		It("lifts the real mannequin's left hand to carry the ball and puts it back after", [this]()
		{
			USkeletalMesh* Manny = LoadObject<USkeletalMesh>(nullptr, TEXT("/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple.SKM_Manny_Simple"));
			UAnimSequenceBase* Piloting = LoadObject<UAnimSequenceBase>(nullptr, TEXT("/Game/Quidditch/Animations/Piloting/Anim_Piloting.Anim_Piloting"));
			UAnimSequenceBase* GrabAnim = LoadObject<UAnimSequenceBase>(nullptr, TEXT("/Game/Quidditch/Animations/Rider/Anim_QuaffleGrab.Anim_QuaffleGrab"));
			if (!TestNotNull(TEXT("Mannequin"), Manny) || !TestNotNull(TEXT("Piloting animation"), Piloting)
				|| !TestNotNull(TEXT("Grab animation"), GrabAnim)) return;

			URiderAnimDataAsset* RiderData = NewObject<URiderAnimDataAsset>();
			RiderData->PilotingAnimation = Piloting;
			RiderData->GrabAnimation = GrabAnim;
			FQuidditchTestWorld::SetObjectProperty(Broom, TEXT("RiderAnimData"), RiderData);

			USkeletalMeshComponent* Rider = Broom->GetRiderMesh();
			Rider->SetRelativeRotation(FRotator(0.f, -90.f, 0.f));
			Rider->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
			Rider->SetSkeletalMeshAsset(Manny);
			Rider->SetAnimInstanceClass(UBroomRiderAnimInstance::StaticClass());
			TestWorld->Possess(Broom);

			auto HandAboveHips = [Rider]()
			{
				return (Rider->GetBoneLocation(TEXT("hand_l")) - Rider->GetBoneLocation(TEXT("pelvis"))).Z;
			};

			FlyFor(1.f, 0.f);
			const float Resting = HandAboveHips();

			TestWorld->SpawnQuaffle(Broom->GetActorLocation() + Broom->GetActorForwardVector() * 100.f);
			Broom->PerformPickupQuaffle();
			if (!TestTrue(TEXT("Holding the Quaffle"), Broom->IsHoldingQuaffle())) return;
			FlyFor(1.2f, 0.f);
			const float Carrying = HandAboveHips();

			Broom->DropQuaffle();
			FlyFor(1.f, 0.f);
			const float Released = HandAboveHips();

			AddInfo(FString::Printf(TEXT("Left hand above the hips: %.1f cm resting, %.1f cm carrying, %.1f cm after letting go"),
				Resting, Carrying, Released));
			TestTrue(TEXT("Hand comes up to carry the ball"), Carrying > Resting + 15.f);
			TestTrue(TEXT("Hand goes back to the broom"), FMath::Abs(Released - Resting) < 10.f);
		});
	});

	Describe("Stun", [this]()
	{
		It("wears off after its duration", [this]()
		{
			Broom->ApplyStun(1.f, 0.f);
			TestTrue(TEXT("Stunned"), Broom->IsStunned());

			TestWorld->Tick(1.1f);
			TestFalse(TEXT("Recovered"), Broom->IsStunned());
		});

		It("prevents picking up the Quaffle", [this]()
		{
			TestWorld->SpawnQuaffle(FVector(100.f, 0.f, 0.f));
			Broom->ApplyStun(5.f, 0.f);

			Broom->PerformPickupQuaffle();
			TestFalse(TEXT("Stunned broom can't pick up"), Broom->IsHoldingQuaffle());
		});
	});

	Describe("Bludger hit (ragdoll)", [this]()
	{
		It("drops the Quaffle, blocks pickup and recovers on respawn", [this]()
		{
			AQuaffle* Quaffle = TestWorld->SpawnQuaffle(FVector(100.f, 0.f, 0.f));
			Broom->PerformPickupQuaffle();
			if (!TestTrue(TEXT("Holding before hit"), Broom->IsHoldingQuaffle())) return;

			constexpr float RagdollDuration = 2.f;
			constexpr float RespawnDelay = 3.f;
			Broom->TriggerRagdoll(FVector::ForwardVector, 1000.f, RagdollDuration, RespawnDelay);

			TestFalse(TEXT("Quaffle dropped"), Broom->IsHoldingQuaffle());
			TestTrue(TEXT("Quaffle is free"), Quaffle->CanBePickedUp());
			TestTrue(TEXT("Stunned"), Broom->IsStunned());
			TestFalse(TEXT("Pickup on cooldown"), Broom->CanPickupQuaffle());

			// Between the end of the ragdoll and the respawn the broom must stay grounded.
			TestWorld->Tick(RagdollDuration + 0.5f);
			TestTrue(TEXT("Still stunned until respawn"), Broom->IsStunned());

			TestWorld->Tick(RespawnDelay - RagdollDuration);
			TestFalse(TEXT("Recovered after respawn"), Broom->IsStunned());
			TestTrue(TEXT("Can pick up again"), Broom->CanPickupQuaffle());
		});
	});
}

#endif // WITH_DEV_AUTOMATION_TESTS
