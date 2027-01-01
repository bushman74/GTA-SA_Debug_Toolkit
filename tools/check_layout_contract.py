#!/usr/bin/env python3
"""Check the active sa_modern x86-64 layout file against known v0.5.0 contracts.

These are the classes and fields whose layouts differ from the 32-bit game and whose
raw 32-bit offsets caused live SA:COOP x86-64 crash/regression bugs. Run this before
testing SA:COOP or after regenerating a layout file to ensure the resolver metadata
still describes the real build.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# class -> size (bytes)
CLASS_SIZES = {
    'CPathNode': 40,
    'CTagManager::TagDesc': 16,
    'CPickup': 40,
    'CEntryExit': 64,
    'building_swap_struct': 16,
    'invisibility_setting_struct': 8,
    'CTaskSimpleCarSetPedInAsDriver': 56,
    'CEventScriptCommand': 40,
    'CTaskSimpleFight': 64,
    'CAEPedSpeechAudioEntity': 304,
    'CPedModelInfo': 96,
    'CPhysical': 400,
    'AnimBlendFrameData': 32,
    'CAnimBlendHierarchy': 40,
    'CAnimBlendAssocGroup': 32,
    'CAnimManager::AnimAssocDefinition': 56,
    'CObject': 496,
    'CAutomobile': 2976,
    'CPed': 2432,
    'CVehicle': 1840,
    'CWanted': 928,
    'CPlayerInfo': 464,
    'script_searchlight_struct': 152,
    'HeliSearchLight': 76,
    'tVehicleAudioSettings': 36,
    'sRadarTrace': 48,
    'CVehicleAnimGroup': 148,
    'CAnimBlendAssocGroup': 32,
    'CAnimBlendStaticAssociation': 32,
    'CAnimBlock': 32,
    'CAnimBlendClumpData': 40,
    'AnimBlendUpdateData': 104,
    'CMatrix': 80,
    'CFontDetails': 64,
    'CFontRenderState': 52,
    'CMouseControllerState': 20,
    'CDamageManager': 24,
    'CProjectileInfo': 56,
    'CEventKnockOffBike': 80,
    'COnscreenTimer': 340,
    'COnscreenCounterEntry': 68,
    'IplDef': 52,
    'CStoredCar': 64,
    'C2dEffect': 64,
    'CGarage': 248,
    'CPlayerPedData': 216,
    'CPedIntelligence': 1080,
    'CRunningScript': 272,
    'CAnimBlendAssociation': 96,
    'CDummy': 88,
    'CEntity': 88,
    'CPlaceable': 32,
}

# (class, field) -> offset (bytes)
FIELD_OFFSETS = {
    ('CPathNode', 'CoorsX'): 16,
    ('CPathNode', 'CoorsY'): 18,
    ('CPathNode', 'Group'): 31,
    ('CPathNode', 'WaterNode'): 32,
    ('CTagManager::TagDesc', 'm_pEntity'): 0,
    ('CTagManager::TagDesc', 'm_alpha'): 8,
    ('CPickup', 'MonetaryValue'): 16,
    ('CPickup', 'Type'): 36,
    ('CPickup', 'State'): 37,
    ('building_swap_struct', 'pBuilding'): 0,
    ('building_swap_struct', 'NewModelIndex'): 8,
    ('building_swap_struct', 'OldModelIndex'): 12,
    ('invisibility_setting_struct', 'pEntity'): 0,
    ('CTaskSimpleCarSetPedInAsDriver', 'm_bWarpingInToCar'): 48,
    ('CTaskSimpleFight', 'm_nComboSet'): 56,
    ('CTaskSimpleFight', 'm_nCurrentMove'): 57,
    ('CAEPedSpeechAudioEntity', 'b_Initialised'): 184,
    ('CAEPedSpeechAudioEntity', 'm_PedType'): 186,
    ('CAEPedSpeechAudioEntity', 'm_VoiceID'): 188,
    ('CPedModelInfo', 'm_pHitColModel'): 72,
    ('CPhysical', 'm_vecAttachPosnOffset'): 336,
    ('CPhysical', 'm_vecAttachTiltOffset'): 348,
    ('CPhysical', 'm_AttachQuat'): 360,
    ('AnimBlendFrameData', 'boneTag'): 24,
    ('AnimBlendUpdateData', 'apAnimBlendNodeArrays'): 8,
    ('CStencilShadowObject', 'm_pOwner'): 0,
    ('CStencilShadowObject', 'm_nNumShadowTriangles'): 8,
    ('CAnimBlendHierarchy', 'm_pSequences'): 8,
    ('CObject', 'ObjectCreatedBy'): 408,
    ('CAutomobile', 'm_aCarNodes'): 2008,
    ('CPed', 'm_PedSpeechAudioEntity'): 824,
    ('CPed', 'm_PedWeaponAudioEntity'): 1128,
    ('CPed', 'm_pFire'): 2288,
    ('CVehicle', 'm_pFire'): 1520,
    ('CWanted', 'm_PoliceScannerAudioEntity'): 776,
    ('CWanted', 'm_WantedLevel'): 44,
    ('CPlayerInfo', 'Score'): 240,
    ('CPlayerInfo', 'DisplayScore'): 244,
    ('CPlayerInfo', 'PlayerState'): 280,
    ('CPlayerInfo', 'MaxHealth'): 395,
    ('CPlayerInfo', 'MaxArmour'): 396,
    ('CPlayerInfo', 'bGetOutOfJailFree'): 397,
    ('CPlayerInfo', 'bFreeHealthCare'): 398,
    ('script_searchlight_struct', 'SearchLightPointAt'): 20,
    ('script_searchlight_struct', 'pSearchLightSourceEntity'): 72,
    ('HeliSearchLight', 'radius'): 24,
    ('HeliSearchLight', 'brightness'): 28,
    ('tVehicleAudioSettings', 'RadioType'): 27,
    ('sRadarTrace', 'position'): 8,
    ('sRadarTrace', 'ReferenceIndex'): 20,
    ('sRadarTrace', 'nBlipSprite'): 40,
    ('sRadarTrace', 'bBlipRemain'): 41,
    ('CVehicleAnimGroup', 'm_firstGroup'): 0,
    ('CVehicleAnimGroup', 'm_secondGroup'): 1,
    ('CVehicleAnimGroup', 'm_flags'): 4,
    ('CVehicleAnimGroup', 'm_offsets'): 64,
    ('CAnimBlendAssocGroup', 'm_pAnimBlock'): 0,
    ('CAnimBlendAssocGroup', 'm_aAssociationArray'): 8,
    ('CAnimBlendAssocGroup', 'm_numAssociations'): 16,
    ('CAnimBlendAssocGroup', 'm_idOffset'): 20,
    ('CAnimBlendStaticAssociation', 'm_pAnimBlendHierarchy'): 24,
    ('CAnimBlock', 'm_loaded'): 16,
    ('CAnimBlock', 'm_numAnims'): 24,
    ('CAnimBlendClumpData', 'm_pFrameDataArray'): 32,
    ('AnimBlendUpdateData', 'apAnimBlendNodeArrays'): 8,    ('CMatrix', 'xx'): 0,
    ('CMatrix', 'xy'): 16,
    ('CMatrix', 'xz'): 32,
    ('CMatrix', 'tx'): 48,
    ('CMatrix', 'm_pRwMat'): 64,
    ('CMatrix', 'm_owner'): 72,
    ('CFontDetails', 'Color'): 0,
    ('CFontDetails', 'ScaleX'): 4,
    ('CFontDetails', 'ScaleY'): 8,
    ('CFontDetails', 'Justify'): 24,
    ('CFontDetails', 'Style'): 52,
    ('CFontRenderState', 'Colour'): 20,
    ('CFontRenderState', 'Style'): 44,
    ('CFontRenderState', 'Outline'): 48,
    ('CMouseControllerState', 'm_AmountMoved'): 12,
    ('CDamageManager', 'm_Engine'): 4,
    ('CDamageManager', 'm_Door'): 9,
    ('CDamageManager', 'm_Panels'): 20,
    ('CProjectileInfo', 'm_eProjectileType'): 0,
    ('CProjectileInfo', 'm_pEntProjectileOwner'): 8,
    ('CProjectileInfo', 'm_bProjectileActive'): 28,
    ('CProjectileInfo', 'm_fxSystem'): 48,
    ('CEventKnockOffBike', 'm_vecColSpeed'): 16,
    ('CEventKnockOffBike', 'm_vecColNormal'): 28,
    ('CEventKnockOffBike', 'm_pVehicle'): 72,
    ('COnscreenTimer', 'CounterEntry'): 64,
    ('COnscreenTimer', 'ClockOrCountersToDisplay'): 336,
    ('COnscreenCounterEntry', 'CounterIndex'): 0,
    ('COnscreenCounterEntry', 'CounterIndex2'): 4,
    ('COnscreenCounterEntry', 'CounterString'): 20,
    ('IplDef', 'name'): 16,
    ('IplDef', 'loaded'): 45,
    ('IplDef', 'ignore'): 47,
    ('IplDef', 'ignoreWhenDeleted'): 48,
    ('CStoredCar', 'Bits'): 16,
    ('CStoredCar', 'ModelIndex'): 18,
    ('CStoredCar', 'CarMods'): 20,
    ('C2dEffect', 'm_type'): 12,
    ('C2dEffect', 'attr'): 16,
    ('CGarage', 'pCarToCollect'): 64,
    ('CGarage', 'Type'): 80,
    ('CGarage', 'State'): 81,
    ('CPlayerPedData', 'm_Wanted'): 0,
    ('CPlayerPedData', 'm_pClothes'): 8,
    ('CPlayerPedData', 'm_GroupStuffDisabled'): 72,
    ('CPedIntelligence', 'm_pPed'): 0,
    ('CPedIntelligence', 'm_taskManager'): 8,
    ('CPedIntelligence', 'm_eventGroup'): 200,
    ('CRunningScript', 'ScriptName'): 16,
    ('CRunningScript', 'BaseAddressOfThisScript'): 24,
    ('CRunningScript', 'PCPointer'): 32,
    ('CRunningScript', 'Locals'): 108,
    ('CRunningScript', 'CmpFlag'): 245,
    ('CRunningScript', 'IsThisAMissionScript'): 246,
    ('CRunningScript', 'ThisMustBeTheOnlyMissionRunning'): 268,
}


def default_layout() -> Path:
    env = os.environ.get('GTA_TOOLKIT_LAYOUT')
    if env:
        return Path(env)
    game = Path(os.environ.get('GTA_TOOLKIT_GAME_DIR', Path(__file__).resolve().parents[2] / 'test_game_x64_v050'))
    layouts = sorted((game / 'coop' / 'layouts').glob('*.txt'))
    if layouts:
        return layouts[0]
    return game / 'gta_sa.layouts.txt'


def parse_layout(path: Path):
    classes, fields = {}, {}
    for line in path.read_text(encoding='utf-8', errors='ignore').splitlines():
        if line.startswith('#') or not line.strip():
            continue
        p = line.split('\t')
        if len(p) >= 3 and p[0] == 'class':
            classes[p[1]] = int(p[2])
        elif len(p) >= 4 and p[0] == 'field':
            fields[(p[1], p[2])] = int(p[3])
    return classes, fields


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--layout', default=str(default_layout()))
    ap.add_argument('--json', dest='json_out', default=None)
    args = ap.parse_args()
    path = Path(args.layout)
    failures = []
    if not path.exists():
        failures.append(f'layout file missing: {path}')
        classes, fields = {}, {}
    else:
        classes, fields = parse_layout(path)
    if path.exists():
        for cls, expected in CLASS_SIZES.items():
            actual = classes.get(cls)
            if actual != expected:
                failures.append(f'class {cls}: expected {expected}, got {actual}')
        for (cls, mem), expected in FIELD_OFFSETS.items():
            actual = fields.get((cls, mem))
            if actual != expected:
                failures.append(f'{cls}::{mem}: expected {expected}, got {actual}')
    report = {
        'ok': not failures,
        'layout': str(path),
        'classes_checked': len(CLASS_SIZES),
        'fields_checked': len(FIELD_OFFSETS),
        'failures': failures,
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2), encoding='utf-8')
    if failures:
        for f in failures:
            print('FAIL:', f)
        return 1
    print(f'layout contract: ok ({len(CLASS_SIZES)} classes, {len(FIELD_OFFSETS)} fields) [{path}]')
    return 0


if __name__ == '__main__':
    sys.exit(main())
