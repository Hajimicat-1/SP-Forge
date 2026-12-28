// A presentation actor may be created without a prior gameplay pawn. Exercise
// only timers, stream completion and the shared widget, never TickAnimation.
if(InviteTest){
    const int32 Result=[&]()->int32{
        Target->SetComponentTickEnabled(false);
        auto* Subject=Target;
        if(InviteMesh){
            Subject=NewObject<USkeletalMeshComponent>(Owner);
            Subject->SetAnimationMode(EAnimationMode::AnimationSingleNode);
            Subject->SetDisablePostProcessBlueprint(true);
            Subject->bPauseAnims=true;
            Subject->SetSkeletalMeshAsset(InviteMesh);
            Subject->RegisterComponent();
            Subject->SetComponentTickEnabled(false);
            SP_REQUIRE(!Subject->GetPostProcessInstance(),"invitation peer has no post instance");
        }
        auto Advance=[&](int Frames){
            constexpr float Delta=1.f/60.f;
            for(int I=0;I<Frames;++I){
                ++GFrameCounter;
                W->TimeSeconds+=Delta;
                W->RealTimeSeconds+=Delta;
                Subject->SetLastRenderTime(W->GetTimeSeconds());
                Target->SetLastRenderTime(W->GetTimeSeconds());
                W->GetTimerManager().Tick(Delta);
                FlushAsyncLoading();
                W->GetLatentActionManager().BeginFrame();
                W->GetLatentActionManager().ProcessLatentActions(nullptr,Delta);
                if(View())View()->Tick(FGeometry(),Delta);
            }
        };
        SP_REQUIRE(!View() && !FindObject<UClass>(nullptr,*PanelPath),"no preloaded panel or prior world");
        Advance(80);
        auto* UI=View();
        SP_REQUIRE(UI && UI->IsInViewport() && Overlay->GetChildren()->Num()==1,"panel bootstraps from a paused host");
        auto* Panel=Cast<UBorder>(UI->GetWidgetFromName(TEXT("CloakPanel")));
        SP_REQUIRE(Panel && !Panel->IsVisible() && !PC->bShowMouseCursor,"starts without capturing the cursor");
        const auto& Route=Config.Routes[InviteRoute];
        const int32 Levels=Subject->GetNumLODs();
        auto Matches=[&](){
            for(const auto& Rule:Route.Visibility){
                bool Show=true;
                for(const auto& Test:Rule.Value){
                    if(Test.Value==INDEX_NONE){
                        const auto* Flag=FindFProperty<FBoolProperty>(UI->GetClass(),Test.Key);
                        if(!Flag)return false;
                        Show&=!Flag->GetPropertyValue_InContainer(UI);
                    }else{
                        const auto* Index=FindFProperty<FIntProperty>(UI->GetClass(),Test.Key);
                        if(!Index)return false;
                        Show&=Index->GetPropertyValue_InContainer(UI)==Test.Value;
                    }
                }
                for(int L=0;L<Levels;++L)if(Subject->IsMaterialSectionShown(Rule.Key,L)!=Show)return false;
            }
            return Levels>0;
        };
        SP_REQUIRE(Matches(),"initial invitation masks match current settings");
        auto Press=[&](const FString& Key){
            for(bool Down:{true,false}){
                SimInput->SetTestKey(EKeys::LeftControl,Down && SPHasMod(Key,TEXT("Ctrl")));
                SimInput->SetTestKey(EKeys::LeftAlt,Down && SPHasMod(Key,TEXT("Alt")));
                SimInput->SetTestKey(EKeys::LeftShift,Down && SPHasMod(Key,TEXT("Shift")));
                SimInput->SetTestKey(FKey(*SPPhysical(Key)),Down);
                Advance(Down?3:6);
            }
        };
        Press(Config.PanelKey);
        SP_REQUIRE(Panel->IsVisible() && PC->bShowMouseCursor,"invitation panel opens");
        Press(Config.PanelKey);
        SP_REQUIRE(!Panel->IsVisible() && !PC->bShowMouseCursor,"invitation panel closes");
        const auto* Outfit=Config.Controls.FindByPredicate([&](const FSPControl& C){
            return C.Outfit() && C.Parents.IsEmpty() && C.Members.ContainsByPredicate(
                [&](int Id){return Config.Bindings[Id].Route==InviteRoute;});
        });
        if(Outfit){
            const auto* State=FindFProperty<FIntProperty>(UI->GetClass(),Outfit->Hidden);
            SP_REQUIRE(State && Outfit->Count()>1,"outfit state found");
            const int32 Initial=State->GetPropertyValue_InContainer(UI);
            for(int I=1;I<=Outfit->Count();++I){
                Press(Outfit->Key);
                SP_REQUIRE(State->GetPropertyValue_InContainer(UI)==(Initial+I)%Outfit->Count() && Matches(),
                           "invitation outfit hotkey updates each managed section");
                if(I==1){
                    for(const auto& Rule:Route.Visibility)for(int L=0;L<Levels;++L)
                        Subject->ShowMaterialSection(Rule.Key,Rule.Key,true,L);
                    Advance(38);
                    SP_REQUIRE(Matches() && State->GetPropertyValue_InContainer(UI)==(Initial+1)%Outfit->Count(),
                               "recovers simultaneous visibility without resetting the outfit");
                }
            }
        }
        SP_REQUIRE(Target->bPauseAnims && !Target->IsComponentTickEnabled() && Target->GetDisablePostProcessBlueprint(),
                   "paused invitation actor unchanged");
        SP_REQUIRE(!InviteMesh || !Subject->GetPostProcessInstance(),"no main graph reinitialization");
        SP_REQUIRE(Overlay->GetChildren()->Num()==1 && View()==UI,"only one panel after repeated timer callbacks");
        UE_LOG(LogTemp,Display,TEXT("SP_INVITE PASS driver=%s route=%d levels=%d sections=%d choices=%d peer=%d"),
               *Mesh->GetName(),InviteRoute,Levels,Route.Visibility.Num(),Outfit?Outfit->Count():0,InviteMesh!=nullptr);
        return 0;
    }();
    if(auto* UI=View())UI->RemoveFromParent();
    CleanupWorld();
    return Result;
}
