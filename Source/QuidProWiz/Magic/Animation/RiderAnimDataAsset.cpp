// Fill out your copyright notice in the Description page of Project Settings.

#include "RiderAnimDataAsset.h"

URiderAnimDataAsset::URiderAnimDataAsset()
{
	// UE5 mannequin skeleton (SK_Mannequin).
	BodyBones = {
		{ TEXT("spine_01"), 0.10f },
		{ TEXT("spine_02"), 0.15f },
		{ TEXT("spine_03"), 0.20f },
		{ TEXT("spine_04"), 0.25f },
		{ TEXT("spine_05"), 0.30f },
	};
	HeadBones = {
		{ TEXT("neck_01"), 0.35f },
		{ TEXT("neck_02"), 0.25f },
		{ TEXT("head"), 0.40f },
	};
}
