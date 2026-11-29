#!/usr/bin/env python3

DECODER_VERSION = "0.8.2"
JSON_PROCESSING_LEVEL = 1

#### Imports

import operator, math


#### Constants

pos_inf = float("inf")
neg_inf = float("-inf")
nan = float("nan")

#### Utility functions

def isFillValue(val, fill_val=None):

    if fill_val is None:
        return (val is None)
    else:
        return (val == fill_val)
    

#### Alignment functions

def split_log(log, logger=lambda x: print("[split_log] " + x)):
    '''
    Splitting log file by looking for the reset of the mission time
    '''

    # Just do two pass: the structure is simpler
    min_mtime = pos_inf
    min_midx = -1
    for i, entry in enumerate(log):
        mtime = entry.get("mission_time", pos_inf)
        if mtime < min_mtime:
            min_mtime = mtime
            min_midx = i

    if min_midx < 0:
        logger("Mission time missing throughout record. Assume all records belong to current profile.")
        return ([], log)
    elif min_midx == 0:
        logger("Mission time monotonically increasing. Assume all records belong to current profile.")
        return ([], log)
    else:
        return (log[:min_midx], log[min_midx:])


def align_log(log1, log2, logger=lambda x: print("[align_log] " + x)):
    '''
    Align two log list to obtain the aligned log of a single profile
    '''
    _, log_before = split_log(log1)
    log_after, _ = split_log(log2)

    if not log_after:
        return log_before
    elif not log_before:
        return log_after

    last_before = pos_inf
    for _entry in reversed(log_before):
        if "mission_time" in _entry:
            last_before = _entry["mission_time"]
    first_after = neg_inf
    for _entry in log_after:
        if "mission_time" in _entry:
            first_after = _entry["mission_time"]
    if last_before > first_after:
        logger("Negative jump in mission time")

    return log_before + log_after


def align_parked(
    L0_dict, 
    fill_value=None, fill_NaT=None, 
    logger=lambda x: print("[align_parked] " + x)
):
    '''
    Move the parked sample in the discrete sample section, if any,
    back to the drift section
    
    Expand the columns for the parked sample section when needed
    '''

    out = {}

    CTD_Discrete = L0_dict.get("CTD_Discrete", [])
    CTD_keep = []
    CTD_move = []

    for _entry in CTD_Discrete:
        if _entry.get("remark", "") == "parked sample":
            CTD_move.append(_entry)
        else:
            CTD_keep.append(_entry)

    out["CTD_Discrete"] = CTD_keep

    num_move = len(CTD_move)

    if num_move == 0:
        return out
    elif num_move > 1:
        logger("More than 1 parked entry in discrete sample section")

    # get the timestamp for parked sample in discrete samples
    tstamp = L0_dict.get("Timestamps", {}).get("StartProfileDescent", fill_NaT)

    # update the "Drift" section

    parked_old = L0_dict.get("Drift", [])
    parked = parked_old.copy()

    for _entry in CTD_move:

        parked.append({
            "TIME": fill_NaT,
            "PRES": _entry["PRES"]
        })

    parked[-1]["TIME"] = tstamp
    out["Drift"] = parked

    # update the "CTD_Drift" section

    CTD_parked = L0_dict.get("CTD_Drift", []).copy()

    if CTD_parked:
        fields = list(dict.fromkeys(
            key for key in [*CTD_move[0], *CTD_parked[0]]
            if key not in {"PRES", "TIME", "remark"}
        ))
        #fields = set(CTD_parked[0].keys()).union(CTD_move[0].keys())
    else:
        fields = [
            key for key in CTD_move[0]
            if key not in {"PRES", "TIME", "remark"}
        ]

        #fields = set(CTD_move[0].keys())

    CTD_parked_new = []
    for _entry in CTD_parked:
        new_entry = {"PRES": _entry.get("PRES", fill_value)}
        for _key in fields:
            new_entry[_key] = _entry.get(_key, fill_value)
        new_entry["TIME"] = _entry.get("TIME", fill_NaT)
        CTD_parked_new.append(new_entry)
    for _entry in CTD_move:
        new_entry = {"PRES": _entry.get("PRES", fill_value)}
        for _key in fields:
            new_entry[_key] = _entry.get(_key, fill_value)
        new_entry["TIME"] = _entry.get("TIME", fill_NaT)
        CTD_parked_new.append(new_entry)
    CTD_parked_new[-1]["TIME"] = tstamp

    out["CTD_Drift"] = CTD_parked_new

    # Process the other sensor-specific discrete/drift section pairs.
    # A drift section is emitted only when at least one moved measurement is
    # non-fill; absent or empty source discrete sections remain uncreated.
    for sensor in ("DO", "ECO", "NITRATE", "OCR", "pH"):
        discrete_name = f"{sensor}_Discrete"
        if discrete_name not in L0_dict:
            continue

        discrete = L0_dict.get(discrete_name, [])
        keep = []
        move = []
        for entry in discrete:
            if entry.get("remark", "") == "parked sample":
                move.append(entry)
            else:
                keep.append(entry)

        if discrete:
            out[discrete_name] = keep

        need_section = any(
            key not in {"PRES", "TIME", "remark"}
            and not isFillValue(value, fill_value)
            for entry in move
            for key, value in entry.items()
        )
        if not need_section:
            continue

        drift_name = f"{sensor}_Drift"
        existing = L0_dict.get(drift_name, []).copy()
        if existing:
            fields = list(dict.fromkeys(
                key for key in [*move[0], *existing[0]]
                if key not in {"PRES", "TIME", "remark"}
            ))
        else:
            fields = [
                key for key in move[0]
                if key not in {"PRES", "TIME", "remark"}
            ]

        merged = []
        if existing:
            for entry in existing:
                new_entry = {"PRES": entry.get("PRES", fill_value)}
                for key in fields:
                    new_entry[key] = entry.get(key, fill_value)
                new_entry["TIME"] = entry.get("TIME", fill_NaT)
                merged.append(new_entry)
        else:
            # Backfill old generic drift rows when this is a new sensor drift
            # section, so its rows align with the existing profile drift data.
            for entry in parked_old:
                new_entry = {"PRES": entry.get("PRES", fill_value)}
                for key in fields:
                    new_entry[key] = fill_value
                new_entry["TIME"] = entry.get("TIME", fill_NaT)
                merged.append(new_entry)

        for entry in move:
            new_entry = {"PRES": entry.get("PRES", fill_value)}
            for key in fields:
                new_entry[key] = entry.get(key, fill_value)
            new_entry["TIME"] = fill_NaT
            merged.append(new_entry)

        merged[-1]["TIME"] = tstamp
        out[drift_name] = merged

    return out


def align_nitrate(
    msg_nitrate, isus_nitrate, direction, 
    fill_value=None, fill_NaT=None, logger=print
):

    out = []

    if direction.lower().startswith("asc"):
        msg_adv = operator.gt
    elif direction.lower().startswith("desc"):
        msg_adv = operator.lt
    else:
        logger("Incorrect specification of direction. No entry is processed.")
        return out

    more_msg = True
    more_isus = True

    tol = 1e-3
    spec_len = len(isus_nitrate[0]["packed_data"])

    msg_iter = iter(msg_nitrate)
    isus_iter = iter(isus_nitrate)

    msg = next(msg_iter)
    isus = next(isus_iter)

    while True:

        p_msg = msg["PRES"]
        p_isus = isus["CTD_depth"]

        no3_msg = msg["nitrate_onboard"]

        if isFillValue(no3_msg, fill_value):

            out.append({
                "PRES": p_msg,
                "TIME": fill_NaT,
                "nitrate_onboard": no3_msg,
                "Spectrum": [fill_value] * spec_len
            })

            try:
                msg = next(msg_iter)
            except StopIteration:
                more_msg = False
                break

        elif abs(p_msg - p_isus) < tol:
            
            out.append({
                "PRES": p_msg,
                "TIME": isus["datetime"],
                "nitrate_onboard": no3_msg,
                "Spectrum": isus["packed_data"].copy()
            })

            try:
                msg = next(msg_iter)
            except StopIteration:
                more_msg = False

            try:
                isus = next(isus_iter)
            except StopIteration:
                more_isus = False

            if (not more_msg) or (not more_isus):
                break

        elif msg_adv(p_msg, p_isus):

            out.append({
                "PRES": p_msg,
                "TIME": fill_NaT,
                "nitrate_onboard": no3_msg,
                "Spectrum": [fill_value] * spec_len
            })

            logger(f"Unmatched msg entry at PRES={p_msg}")

            try:
                msg = next(msg_iter)
            except StopIteration:
                more_msg = False
                break

        else:

            out.append({
                "PRES": isus["CTD_depth"], 
                "TIME": isus["datetime"],
                "nitrate_onboard": fill_value,
                "Spectrum": isus["packed_data"].copy()
            })

            logger(f"Unmatched isus entry at PRES={p_isus}")

            try:
                isus = next(isus_iter)
            except StopIteration:
                more_isus = False
                break

    if more_isus:

        while True:

            out.append({
                "PRES": isus["CTD_depth"], 
                "TIME": isus["datetime"],
                "nitrate_onboard": fill_value,
                "Spectrum": isus["packed_data"].copy()
            })

            logger(f"Unmatched isus entry at PRES={isus['CTD_depth']}")
            
            try:
                isus = next(isus_iter)
            except StopIteration:
                break

    if more_msg:

        while True:

            out.append({
                "PRES": msg["PRES"],
                "TIME": fill_NaT,
                "nitrate_onboard": msg["nitrate_onboard"],
                "Spectrum": [fill_value] * spec_len
            })

            logger(f"Unmatched msg entry at PRES={msg['PRES']}")

            try:
                msg = next(msg_iter)
            except StopIteration:
                break

    return out


def align_pH(
    msg_pH, dura_pH, direction, 
    fill_value=None, fill_NaT=None, logger=print
):

    out = []

    if direction.lower().startswith("asc"):
        msg_adv = operator.gt
    elif direction.lower().startswith("desc"):
        msg_adv = operator.lt
    else:
        logger("Incorrect specification of direction. No entry is processed.")
        return out

    more_msg = True
    more_dura = True
    
    tol = 1e-3

    msg_iter = iter(msg_pH)
    dura_iter = iter(dura_pH)

    msg = next(msg_iter)
    dura = next(dura_iter)

    while True:

        p_msg = msg["PRES"]
        p_dura = dura["CTD_depth"]

        pH_msg = msg["pH_V"]

        if isFillValue(pH_msg, fill_value):

            out.append({
                "PRES": p_msg,
                "TIME": fill_NaT,
                "VRS_PH": pH_msg,
                "VK_PH": fill_value
            })

            try:
                msg = next(msg_iter)
            except StopIteration:
                more_msg = False
                break

        elif abs(p_msg - p_dura) < tol:
            
            out.append({
                "PRES": p_msg,
                "TIME": dura["datetime"],
                "VRS_PH": dura["Vrs_mean"],
                "VK_PH": dura["Vk_mean"]
            })

            try:
                msg = next(msg_iter)
            except StopIteration:
                more_msg = False

            try:
                dura = next(dura_iter)
            except StopIteration:
                more_dura = False

            if (not more_msg) or (not more_dura):
                break

        elif msg_adv(p_msg, p_dura):
            
            out.append({
                "PRES": p_msg,
                "TIME": fill_NaT,
                "VRS_PH": pH_msg,
                "VK_PH": fill_value
            })

            logger(f"Unmatched msg entry at PRES={p_msg}")
            
            try:
                msg = next(msg_iter)
            except StopIteration:
                more_msg = False
                break

        else:

            out.append({
                "PRES": dura["CTD_depth"],
                "TIME": dura["datetime"],
                "VRS_PH": dura["Vrs_mean"],
                "VK_PH": dura["Vk_mean"]
            })

            logger(f"Unmatched dura entry at PRES={p_dura}")

            try:
                dura = next(dura_iter)
            except StopIteration:
                more_dura = False
                break

    if more_dura:

        while True:

            out.append({
                "PRES": dura["CTD_depth"], 
                "TIME": dura["datetime"],
                "VRS_PH": dura["Vrs_mean"],
                "VK_PH": dura["Vk_mean"]
            })

            logger(f"Unmatched dura entry at PRES={dura['CTD_depth']}")
            
            try:
                dura = next(dura_iter)
            except StopIteration:
                break

    if more_msg:

        while True:

            out.append({
                "PRES": msg["PRES"],
                "TIME": fill_NaT,
                "VRS_PH": msg["pH_V"],
                "VK_PH": fill_value
            })

            logger(f"Unmatched msg entry at PRES={p_msg}")

            try:
                msg = next(msg_iter)
            except StopIteration:
                break

    return out

