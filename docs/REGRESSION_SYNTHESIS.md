# Regression synthesis protocol (live failure -> permanent test)

This rule is mandatory after any user-reported crash, visual defect, or gameplay regression, especially
ones in SA:COOP on sa_modern x86-64.

## Why the previous tests passed while the game was broken

The TagDesc join crash, the remote-rocket StartFire crash, and the corrupted GPS route all passed the old
scenario suite because those checks did not synthesize the failing state:

- **TagDesc / painted-tag world state**: ordinary test worlds had zero painted tags. `SendState`/`ApplyState`
  only iterate non-empty `CTagManager::TagDesc` entries; with an empty array the wrong x64 stride or a wrong
  `SetAlpha` overload was never reached.
- **StartFire / CVector ABI**: tests fired or spawned explosions through one hook path but did not drive the
  *paired remote* path that reaches `CFireManager::StartFire(CVector, ...)`. No test checked hook/call
  signatures against Windows x64 by-value structure rules.
- **GPS route**: the check only asserted `nodes >= 2`. A wrong `CPathNode` stride still produced a plausible
  node count while the actual coordinates were garbage, so the test passed with an unusable route.

## Required steps for every live failure category

1. **Record the trigger category**, not just the symptom: non-empty pointer array, remote-sender path,
   by-value struct ABI, hidden sret return, serialization round-trip, geometry/UI semantics, etc.
2. **Synthesize the precondition in the isolated test environment** using test-only commands/helpers or a
   minimal generated fixture. Do not depend on the user's save or real installation data. For pointer arrays
   use at least two live entries so the second slot exercises the stride/padding.
3. **Add a semantic assertion**, not only "no crash" or a count:
   - geometry: first/last node near requested endpoints, max step and total length in range;
   - state sync: the receiving side's actual values/alpha/flags changed on all entries;
   - ABI path: both sender and receiver remain ready/online after repeated remote events.
4. **Prove the test can fail**: run it before the fix when practical (or temporarily revert the fix / test the
   old branch), and record the failing result; then run it after the fix. A test that also passed before the
   fix is not a regression test.
5. **Make it permanent** in `repos/sa_coop/tools/modern/testrun.py` (`feature-host`, `feature-paired`, or a
   dedicated scenario included in `suite`) or in the toolkit campaign that owns the behavior. Add test-only
   code only behind `COOP_TESTBOT` (or the toolkit's test guards).
6. **Update docs and state**: `repos/sa_coop/docs/X64_LAYOUT_ABI_AUDIT.md` (layout/ABI defects), this file,
   `WORKFLOW.md`, `ROADMAP.md`, `COVERAGE.md`/`README.md` as applicable, and `PROGRESS.md` with evidence paths.
7. **Run the real checks** (`audit.py`, `offline.py`, `fsd_check.py`, `i18n_check.py`, builds, the affected
   runtimes) and sync the rebuilt DLLs to all active isolated game directories before reporting.
8. **Commit/push** the test with the fix and the required attribution sentence.

## Layout/ABI invariants to check whenever game structures are touched

- Every size/offset/stride goes through `GAME_CLASS_SIZE` / `GAME_FIELD_OFFSET` (or toolkit layout lookup);
  no raw legacy byte offset, stride, or fixed-size local buffer for a game structure.
- Structures/arrays containing pointers are exercised with at least two live elements.
- Hook and call signatures match Windows x64: `CVector` and other value structs are passed by value
  (hidden pointer), struct returns use hidden sret pointers, and return types match. Use `HookFn` vs
  `HookFnShift` deliberately; do not leave legacy dummy-`edx` signatures on modern-only paths.
- Run `python tools/check_layout_contract.py` in the toolkit and `python tools/modern/audit.py` +
  `offline.py` in SA:COOP after any layout/symbol regeneration.

## Concrete regression checks now enforced

- SA:COOP `feature-host`: `gps_route_geometry` (CPathNode stride/fields, endpoint and step/length checks).
- SA:COOP `feature-paired`: `tag_state_sync_layout` (two live TagDesc entries, host paint -> partner apply,
  quiet `CVisibilityPlugins::SetUserValue` path) and `remote_rocket_explosion_fire_abi` (repeated remote
  rocket explosions through `CFireManager::StartFire(CVector)` with both clients ready/alive).
- Toolkit `tools/check_layout_contract.py`: 51 class sizes and 119 field offsets that differ from or matter
  for the 32-bit target on sa_modern v0.5.0.

The `tag_state_sync_layout` check itself failed on its first run and uncovered a further bug: legacy key
`0x49CD30` mapped to the public `CTagManager::SetAlpha(CEntity*, uint8)` overload, but `ApplyState` passes
an `RpAtomic*` to the inlined private `SetAlpha(RpAtomic*, uint8)` path. The catalog mapping now resolves to
`CVisibilityPlugins::SetUserValue(RpAtomic*, uint16)` on x64, and the check passes.

## 2027-01-02 01:27 bike crash — a regression introduced by an untested hook ABI change

The first audit fix for `HookDoorOffsets` replaced the legacy hook with a **free function returning `CVector`**.
On MSVC x64 a free function returning a 12-byte struct receives its hidden return buffer in RCX and its first
explicit argument in RDX; a **member** function returning the same struct keeps `this` in RCX and receives the
return buffer in RDX. The hook therefore swapped `CVehicleAnimGroup*` and the output pointer. Its zero fallback
wrote zeroes into `CVehicleAnimGroup::m_firstGroup/m_secondGroup/m_flags`, and the later bike pick-up resolved
the wrong animation group with a null hierarchy and crashed in `CAnimManager::UncompressAnimation`.

Why the suite missed it: every test used `warp_vehicle` (a script warp) rather than a player entering a vehicle,
so `CCarEnterExit::GetPositionToOpenCarDoor` / `CVehicleAnimGroup::ComputeAnimDoorOffsets` was never called.
After the fix, `feature-host` now runs `bike_anim_group_probe`, `tipped_bike_pickup_entry` and
`bike_anim_group_preserved`, which tip a real bike, invoke `TASK_ENTER_CAR_AS_DRIVER`, and verify the group's
fields and hierarchy pointers before and after entry. `repos/sa_coop/tools/modern/abi_audit.py` statically
scans active x64 hooks for aggregate-return and by-value-struct catalog symbols and fails on unreviewed ones;
`check_layout_contract.py` also validates `CVehicleAnimGroup`, `CAnimBlendAssocGroup`,
`CAnimBlendStaticAssociation`, `CAnimBlock`, `CAnimBlendClumpData` and `AnimBlendUpdateData`.

**Rules added:** never change a hook's ABI without a runtime test that calls the real hooked function through
its normal gameplay path (not a script/teleport shortcut); verify struct-return and value-parameter conventions
against the actual x64 disassembly/PDB and record reviewed hooks in `abi_audit.py`; test that critical state
before/after the call is unchanged, not only that the process survives.

## Additional generalized native-defect classes (2027-01-02 deep audit)

The deep audit in sa_coop `tools/modern/deep_audit.py` covers more than hand-picked layout fields:

- **Direct vtable hook ABI**: `SwapVTableKey` hooks must use the raw x64 member ABI on Windows x64
  (this in RCX, first explicit argument in RDX); the legacy `__fastcall` dummy-`edx` convention is
  only for the x86 target / `HookFnShift`. The scanner resolves the actual vtable slot from the PE
  image and PDB symbols and compares signatures. This caught `HookObjectDelete` (flags read from R8
  instead of RDX) and `HookSetInDriver/Passenger/Out` (`CPed*` read from R8 instead of RDX).
- **Wrong overload bindings**: legacy catalogue addresses can name an overload that is not emitted
  in sa_modern. Check both arity and return category against the real symbol; if the emitted symbol
  has a different arity (e.g. legacy two-arg `CKeyGen::GetKey(const char*, int)` vs emitted one-arg
  `GetKey(const char*)`), implement the missing semantics locally and add a runtime test.
- **Raw calls omit C++ default arguments**: a raw `Call<key>` with fewer arguments than the target
  symbol does not get defaulted arguments; every parameter must be supplied. (Found for
  `CCoronas::RegisterCorona`'s trailing `bFogDims`.)
- **Return-value propagation**: hook detours must match non-void target returns (enum/bool/uint8_t/
  pointer) and return the original result; discarding a return value is an ABI defect even when
  current callers happen to ignore it.
- **C API signatures**: RenderWare/Vorbis/Direct3D functions without MSVC-decorated names are checked
  from `tools/modern/c_api_signatures.json` (header-derived).
- **Whole-tree checks**: class-sized fixed literal memcpy/memset/memmove, raw Field/+0x, ScriptSpace
  accesses, unbounded string calls across all src trees, and required semantic regression checks/
  TestBot commands are part of `deep_audit.py`. A zero-error deep audit is required alongside
  `audit.py`, `abi_audit.py`, `offline.py` and the 51-class/119-field layout contract.


## 2027-01-02 04:22 smoking-emote crash — wrong layout member name resolves to a valid wrong x64 field

`GAME_FIELD_OFFSET(cls, member, legacyOffset)` uses the constant only on the 32-bit target; on
x86-64 it resolves `member` by name through the layout file (including base classes) and terminates
only when the name is missing. A wrong but **existing** member name therefore silently resolves to
its real x64 offset. Both `Emotes.cpp` (INTRO branch) and `Anims.cpp` (`CurrentActivity` script
named-task pointer) requested `GAME_FIELD_OFFSET("CTaskSimpleAnim", "m_bIsFinished", 0x08)` while
meaning `m_pAnim` (legacy 0x08, x64 0x10). On x64 `Field<void*>` read `m_bIsFinished` at 0x18
(bool + padding) as a pointer; `anim::CurrentTime` dereferenced it + 0x38 and crashed when the user
played Smoke (emote 201) from the animation menu.

Why the suite missed it: the animation menu Play/window path had TestBot commands (`anims_menu`,
`anims_play`) but no permanent feature check, and `feature-host` only exercised script/vehicle
paths. After the fix, `feature-host` opens the menu, plays Smoke through the menu Play action,
waits for the INTRO->MAIN transition (stage 3, total > 0, at > 0), asserts health/position
preserved, and stops with the pad to verify cleanup (`emote_menu_started`,
`emote_smoke_intro_to_main`, `emote_smoke_stop_cleanup`).

Static guard: `repos/sa_coop/tools/modern/deep_audit.py` now parses layout classes/fields/bases and
has category `field_binding`, rejecting pointer/float `Field<T>` reads of boolean-named members
(`m_bX`/`bX`/`b_`). This flags both pre-fix sites and covers all `GAME_FIELD_OFFSET` references;
`offline.py` separately guarantees every referenced class/member exists (including bases).

**Rules added:** never write a legacy fallback offset with a guessed or inherited member name; use
the defining class's real member name; when adding a `GAME_FIELD_OFFSET` for a pointer field, check
the resolved x64 offset in the layout or run `deep_audit.py`; add a permanent menu/input-path
regression for every animation/UI menu action that reaches game tasks, not just a direct script
command.


## Code-first causal study protocol (2027-01-02)

Before proposing any probe, build the causal chain from source and map it (protocol message ->
handler -> state -> game call -> serializer -> receiver -> loader -> apply -> observable). Keep
`docs/CODE_MAP.json` and `docs/SAVE_FORMAT.json` current; surface every untested operation,
message, menu action and save field. Treat host world saves and partner profiles as hostile input:
enumerate every save block/field from the source format, mutate meaningful boundaries, reject
out-of-bounds values through `save::Check`, and load representative accepted variants in isolated
tests. Verify visual geometry (radar arrows, markers, waypoints) with direction/tolerance
assertions against actual remote state. Full rules: SA:COOP `docs/CODE_FIRST_CAUSAL_STUDY.md`.

## Second pass (2027-01-02): pause-map arrows, save/profile boundaries, all-transfer simulation

Three new whole-program tools make the code-first study concrete: `causal_map.py` enumerates
every protocol handler/writer, module callback/hook, TestBot command, semantic check and save
block; `save_format.py` decomposes the 28 PC save blocks and generates checksum-corrected boundary
mutations (1,319 field descriptors, 1,923 cases); `profile_format.py` decomposes the SCPF partner
profile and its 55 boundary cases.

Fixes found by source-derived mapping and boundary simulation:
- **Remote arrow on the pause map**: the map is north-up (`CMenuManager::DisplayingMap`) while
  `gTransformHeading` keeps the gameplay camera's stale rotation; remote arrows subtracted it.
  Check `DisplayingMap` and test heading sync plus map/radar formulas (`partner_arrow_heading_sync`,
  `partner_arrow_map_formula`).
- **Host save validation**: `SaveRoom.scriptSpaceAt` must be PC's `0xA49960`, not the truncated
  x64 runtime pointer (otherwise every mission-base save is rejected); `save::Check` now validates
  `CollectedPickUpIndex < 20` (ring index used later as an array index), radar sprite 0..63,
  BlipType, tracking blips only on COORDS/CONTACT (otherwise Draw3dMarkers can dereference a
  missing entity), pickup blip PoolIndex low16 <620 (GetActualPickupIndex indexes aPickUps
  unchecked), and radio news-banter index 0..21 for pending NEWS (OOB table read in
  ChooseDJBanterIndex). The real host-tag save path is covered by `save_transfer_partner_tag_layout`.
- **Partner profile boundary**: ApplyProfile now rejects weapon count >13, out-of-range side
  progress counts, non-finite stat/fat/muscle floats and unknown body clothing keys, sanitises
  accessories/tattoos through `TakeOffUnknownClothes`, normalises perk bools and clamps ammo.
- **Players menu**: the money-gift success note no longer says it gave a weapon.

**Rules:** before claiming a save/transfer path is covered, decompose its entire source format
into machine-readable fields, mutate every meaningful boundary with a valid checksum, run the
real validator, and load representative accepted variants; treat profile blobs and world saves
identically as hostile remote input. Check visual direction markers against the game's own
map/radar formulas and real heading data.
