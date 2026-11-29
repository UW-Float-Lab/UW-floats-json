#!/usr/bin/env python3

DECODER_VERSION = "0.8.2"
JSON_PROCESSING_LEVEL = 0

import io, re, csv, itertools
from datetime import datetime, timezone, UTC
from decimal import Decimal

#### Default configurations


#### constants

nan = float("nan")
SENTINEL = object()


#### Regular expressions

# regex for parsing dimensionful numbers
num_str = r"([+-.0-9]+)"
dim_num_str = r"([+-.0-9]+)\s*([a-zA-Z]+)"
dim_num_rx = re.compile(dim_num_str)

# regex for various date-time formats
mmmd_hms_y = r"[A-Z][a-z]{2}\s+[0-9]+\s+[0-9]+:[0-9]+:[0-9]+\s+[0-9]+"
mmmdy_hms = r"[A-Z][a-z]{2}\s+[0-9]+\s+[0-9]+\s+[0-9]+:[0-9]+:[0-9]+"
mmdy_hms = r"[0-9]+/[0-9]+/[0-9]+\s+[0-9]+:[0-9]+:[0-9]+"

# regex for mission header
mission_config_rx = re.compile(r"\$ Mission configuration for\s+([A-Za-z0-9]+)\(([0-9]+)\)\s+FwRev(\s+[_A-Za-z0-9]+)?\s+([0-9]+):")

# regex for mission parameters
mission_params_rx = re.compile(r"\$ ([A-Za-z0-9]+)\((.*?)\)(?: \[(.*?)\])?")

# regex for mission generator
msg_gen_rx = re.compile(r"\$ (?:.*?)-msggen if=((?:.*?)\.msg\.bin) of=((?:.*?)\.msg)")

# regex for Profile terminated line
profile_terminated_rx = re.compile(r"\$ Profile ([0-9]+)\.([0-9]+) terminated: .*? (" + mmmd_hms_y + ")$")

# regex for detecting the start of discrete samples
discrete_sample_rx = re.compile(r"\$ Discrete samples: ([0-9]+)")

# regex for high resolution discrete samples
discrete_hires_rx = re.compile(r"# Trigger for high-resolution profile:\s*(.*)$")

# regex for detecting the start of continuous samples
discrete_hires_rx2 = re.compile(r"#\s+(" + mmmdy_hms + r")\s+(\w+)SerNo\[([0-9]+)\]\s+NSample\[([0-9]+)\]")

# regex for empty discrete profile
discrete_empty_rx = re.compile(r"# Empty.*? profile.")

# regex for assimilation model
cont_assim_rx = re.compile(r"# Bin-averaging assimilation model:\s+(.*)$")

# regex for detecting the start of continuous samples
cont_header_rx = re.compile(r"#\s+(" + mmmdy_hms + r")\s+(\w+)SerNo\[([0-9]+)\]\s+NSample\[([0-9]+)\]\s+NBin\[([0-9]+)\]")

# regex for the body of continuous samples
cont_data_rx = re.compile(r"([A-F0-9]+)(?:\[([0-9]+)\])?")

# regex for detecting the start of GPS data
gps_header_rx = re.compile(r"# GPS fix obtained in ([0-9]+)")

# regex for Iridium x, y, z coordinates
irid_geo_rx = re.compile(r"IridiumGeo: <x,y,z>:\s*([\S]+)\s+([\S]+)\s+([\S]+)\s*IrSysTime:\s*([xa-f0-9]+)$")

# regex for Iridium lat,lon coordinates
irid_fix_rx = re.compile(r"IridiumFix: <lon,lat>:\s*([\S]+)\s+([\S]+)\s*IrEpoch:\s*([0-9]+)sec\s*(" + mmdy_hms + ")")

# regex for Navis parked sample
parkPPtM_rx = re.compile(r"PPtM:\s+([1-9][0-9]+)\s+(.*?)$")

# regex for parked sample
parkpt_rx = re.compile(r"ParkPt:\s+(" + mmmdy_hms + r")\s+([0-9]+)\s+(.*)$")

# regex for parked sample
parkpts_rx = re.compile(r"ParkPts:\s+(" + mmmdy_hms + r")\s+([0-9]+)\s+(.*)$")

# regex for parked PT, Flbb sample
parkptflbb_rx = re.compile(r"ParkPtFlbb:\s+(" + mmmdy_hms + r")\s+([0-9]+)\s+(.*)$")

parkpt_empty_rx = re.compile(r": Empty set of park-level.*? samples")

# regex for custom header
custom_header_rx = re.compile(r"^\s+UNIX (?:T|t)ime (.*?)$")

# regex for discrete sampling data
disc_line_rx = re.compile(r"^  +(?:nan|[.0-9]+)")

# regex for Optode air-calibration data
air_cal_rx = re.compile(r"^\s*([A-Za-z0-9]+)AirCal:\s+(" + mmmdy_hms + r")\s+([0-9]+)\s+(.*)$")

# regex for Navis air-calibration data
air_cal_rx2 = re.compile(r"\s*([A-Za-z0-9]+)AirCal:\s+([1-9][0-9]+)\s+(.*)$")

# regex for engineering parameters
engr_rx = re.compile(r"^([A-Za-z0-9]+)=(.*?)$")

# regex for element of array engineering parameters
engr_array_rx = re.compile(r"^([A-Za-z0-9]+)\[([0-9]+)\]=(.*?)$")

# regex for a generic log entry
log_rx = re.compile(r"^\((" + mmmdy_hms + r"),\s+([0-9]+)\s+sec\)\s+([_:A-Za-z0-9]+)\(?\)?\s+(.*?)$")

log_rx2 = re.compile(r"^\((" + mmmdy_hms + r")\)\s+([_:A-Za-z0-9]+)\(?\)?\s+(.*?)$")

# regex for parsing datetime values in engineering datetime information
engr_time_rx = re.compile(r"([0-9]+)\s+(" + mmmdy_hms + ")")

# regex for profile header in .dura and .isus files
dura_header_rx = re.compile(r"Profile: ([0-9]+)\.([0-9]+) [A-Z][a-z]{2} (" + mmmd_hms_y + ")")

# regex for <EOP> line in .dura and .isus files
dura_EOP_rx = re.compile(r"<EOP>\s+:\s+([0-9]+)\.([0-9]+) [A-Z][a-z]{2} (" + mmmd_hms_y + ")")

# regex for dura and isus engineering data
dura_engr_rx = re.compile(r"^H, ([^,]+),(.*)$")

# regex to extract pressure from log during float descant
log_descent_rx = re.compile(r"\s*Pressure:\s+([0-9]+(?:\.[0-9]+))")

# regex to extract pressure from log before float starts to ascend
log_go_deep_rx = re.compile(r"\s*Sequence\s+point\s+detected\s+at\s+([0-9]+(?:\.[0-9]+))\s*dbar")

# regex to extract pressure from log during continuous profiling
log_profile_rx = re.compile(r"\s*Sample [0-9]+ initiated at ([0-9]+(?:\.[0-9]+))\s*dbar")

# regex to extract pressure from log as profile starts
log_profileinit_rx = re.compile(r"\s*PrfId:[0-9]+\s+Pressure:([0-9]+(?:\.[0-9]+))dbar")

# regex to extract piston move
log_pistonmove_rx = re.compile(
    r"([0-9]+)->([0-9]+) (?:[0-9]+\s+)*([0-9]+)\s+"
    r"\[([0-9]+)sec, ([0-9]+(?:\.[0-9]+))Volts, ([0-9]+(?:\.[0-9]+))Amps, CPT:([0-9]+)sec\]"
)

log_pistonmove_ml_rx = re.compile(
    r"([0-9]+)\s*\+\s*([-.0-9]+)\s*([a-z]+)\s+"
    r"\[([0-9]+)sec, ([0-9]+(?:\.[0-9]+))Volts, ([0-9]+(?:\.[0-9]+))Amps, CPT:([0-9]+)sec\]"
)

cp_ser_rx = re.compile(r"(ser[0-9]+): ([A-Za-z0-9]+),\s*([0-9]+)")

cp_flag_rx = re.compile(r"\s*([A-Za-z0-9]+):\s+([+-_A-Za-z0-9]+)\b")

cp_tail_rx = re.compile(r"Resm\s+([0-9]+)\s*,\s+Rstr\s+([0-9]+)\s*,\s+Rbt\s+([0-9]+)")

#### Utility functions

def isFillValue(val, fill_val=None):

    if fill_val is None:
        return (val is None)
    else:
        return (val == fill_val)


def rename_key(in_dict, old_key, new_key, fill=False, fill_value=None):
    '''
    Rename the key of a dictionary
    '''
    val = in_dict.pop(old_key, SENTINEL)
    if (val is SENTINEL):
        if fill:
            in_dict[new_key] = fill_value
    else:
        in_dict[new_key] = val

    return in_dict


def count_sigfig(s):
    '''
    count the number of significant figures in a standardized string
    representing a floating-point value
    '''

    s = s.strip().lower()

    if "e" in s:
        s = s.split("e")[0]

    if "." in s:
        digits = s.replace(".", "").lstrip("0")
        return len(digits)

    digits = s.lstrip("0")
    digits = digits.rstrip("0")
    return len(digits)


def round_to_sigfig(x, sig):
    '''
    Round a number to given number of sig. fig.
    '''
    return float(f"{x:.{sig}g}")


def isFillValue(val, fill_value=None):

    return (val is None) if (fill_value is None) else (val == fill_value)


def parseNaN(val, fill_value=None):
    '''
    parse a string and convert nan to None
    '''
    return fill_value if (val.strip().lower() == "nan") else val


def parseHex(val, fill_value=None):
    '''
    Parse a hexadecimal string into integer
    '''
    return fill_value if (val.strip().lower() == "nan") else int(val, 16)


def parseInt(val, fill_value=None):
    '''
    Parse an integer string into integer. nan is converted to None
    '''
    return fill_value if (val.strip().lower() == "nan") else int(val, 10)


def parseFloat(val, fill_value=None):
    '''
    Parse a floating-point number string into float. nan is converted to None
    '''
    return fill_value if (val.strip().lower() == "nan") else float(val)


def parseDecimal(val, fill_value=None):
    '''
    Parse a floating-point number string into Decimal. nan is converted to None
    '''
    return fill_value if (val.strip().lower() == "nan") else Decimal(val)


def parseDimFloat(val, fill_value=None):
    '''
    Parse a string containing a floating-point value followed by unit into 
    a tuple (number, unit). If nan is encountered None is returned for 
    both number and unit. If the string does not take the expected pattern
    a ValueError is raised
    '''
    
    if val.strip().lower() == "nan": 
        return (fill_value, None)
    if (rx_match := dim_num_rx.match(val)):
        return (float(rx_match[1]), rx_match[2])
    else:
        raise ValueError("Input string does not conform to the expected pattern")


def parseDimInt(val, fill_value=None):
    '''
    Parse a string containing an integer value followed by unit into a tuple
    (number, unit). If nan is encountered None is returned for both. If the 
    string does not conform to the expected pattern a ValueError is raised.
    '''
    if val.strip() == "nan": 
        return (fill_value, None)
    if (rx_match := dim_num_rx.match(val)):
        return (int(rx_match[1]), rx_match[2])
    else:
        raise ValueError("Input string does not conform to the expected pattern")


def decode_hex(
    code, 
    jump = 0x10000, cut = 0x8000, scalar = 1, offset = 0, dp = 0, 
    fill_value=None, extra_fill_keys = None
):
    '''
    Decode hexadecimal code into floating point values, where the code follows a 
    variation of 2's complement, with an arbitrary cut value that separates the 
    positive values from the negative values, and which the cut itself is served
    as a sentinel for non-finite values. In addition, the conversion may involve
    a scale factor `scalar`, and offset `offset`, and is rounded to `dp` decimal
    places
    '''
    if (extra_fill_keys is not None) and (code in extra_fill_keys):
        return fill_value

    # decode hex to unsigned integer
    val = int(code, 16)
 
    # out of range or non-finite values
    if cut - 1 <= val <= cut + 1:
        return fill_value

    # negative values
    elif val > cut:
        val -= jump

    return round(scalar * val + offset, dp)


def decode_if_number(value, fill_value=None):
    '''
    Decode a string IF it can be parsed as a numerical value. Integer is tried
    first and accepted if agree with the floating point representation
    '''
    if value.strip().lower() == "nan":
        return fill_value

    try:
        out1 = int(value)
    except ValueError:
        out1 = None

    try:
        out2 = float(value)
    except ValueError:
        out2 = None

    if out1 is None:
        if out2 is None:
            return value
        else:
            return out2
    else:
        if out1 == out2:
            return out1
        else:
            return out2


def decode_UNIX_time(value, fill_value=None):
    '''
    Decode a string or integer that represent UNIX timestamp (i.e., seconds 
    since UNIX epoch). The resulting datetime object is then recoded using
    the ISO 8601 standard
    '''

    if isinstance(value, str):
        try:
            value = int(value)
        except ValueError:
            return fill_value

    try:
        tstamp = datetime.fromtimestamp(value, tz=timezone.utc)
    except TypeError:
        return fill_value

    return tstamp.isoformat().replace("+00:00", "Z")


def decode_time(value, fill_value=None):
    '''
    Decode a string that represent calendar date time. Common formats for the 
    datetime code are tried until one that works. The resulting datetime object 
    is then recoded using the ISO 8601 standard.
    '''

    # try different format string until seeing the one that works

    if isinstance(value, str):
        try:
            value = datetime.strptime(value, "%b %d %Y %H:%M:%S")
        except ValueError:
            pass

    if isinstance(value, str):
        try:
            value = datetime.strptime(value, "%m/%d/%Y %H:%M:%S")
        except ValueError:
            pass

    if isinstance(value, str):
        try:
            value = datetime.strptime(value, "%m/%d/%Y %H%M%S")
        except ValueError:
            pass

    if isinstance(value, str):
        try:
            value = datetime.strptime(value, "%b %d %H:%M:%S %Y")
        except ValueError:
            pass

    if isinstance(value, str):
        return fill_value
    else:
        return value.isoformat() + "Z"


def dict_to_list(in_dict, fill_value=None):
    l = max(in_dict.keys())
    out = [fill_value] * (l + 1)
    for k, v in in_dict.items():
        out[k] = v
    return out


#### Component functions (for decoding specific part(s) of file/python object)

def infer_instrument(msg_dict):
    '''
    Infer the float type
    '''
    # to be further developed

    config = msg_dict['mission_config']
    model = config["model"]["value"]
    BGC_keywords = {"DuraInit", "IsusInit", "OcrInit", "FlbbMode", "OptodeMode"}


    if model in { "Apf11" }:
        if BGC_keywords.isdisjoint(config):
            return "UW-APEX-Core"
        else:
            return "UW-APEX-BGC"

    elif model in { "Npf" }:
        if BGC_keywords.isdisjoint(config):
            return "NAVIS-Core"
        else:
            return "NAVIS-BGC"

    return "Unknown"


def infer_positioning(msg_dict):
    '''
    Infer the mechanism for positioning the float
    '''

    if "gps" in msg_dict and msg_dict["gps"]:
        return "GPS"
    elif "Iridium" in msg_dict and msg_dict["Iridium"]:
        return "Iridium"
    else:
        return None


def parse_gps(gps_list, fill_value=None, fill_NaT=None):
    '''
    Parse GPS information
    '''
    out = []

    for entry in gps_list:
        out_entry = {}
        out_entry["description"] = "GPS_FIX"
        out_entry["TIME"] = decode_time(entry["time"], fill_NaT)
        out_entry["LATITUDE"] = parseFloat(entry["lat"], fill_value)
        out_entry["LONGITUDE"] = parseFloat(entry["lon"], fill_value)
        out_entry["sat_cnt"] = parseInt(entry["nsat"], fill_value)
        out_entry["time_to_fix"] = parseInt(entry["t_fix"], fill_value)
        out.append(out_entry)

    return out


def parse_iridium(irid_list, fill_value=None, fill_NaT=None):
    '''
    Parse Iridium information
    '''
    out = []

    for entry in irid_list:
        out_entry = {}
        out_entry["LATITUDE"] = parseFloat(entry["lat"], fill_value)
        out_entry["LONGITUDE"] = parseFloat(entry["lon"], fill_value)
        out_entry["TIME"] = decode_time(entry["time"], fill_NaT)
        out_entry["x"], unit = parseDimFloat(entry["x"], fill_value)
        assert unit == "km"
        out_entry["y"], unit = parseDimFloat(entry["y"], fill_value)
        assert unit == "km"
        out_entry["z"], unit = parseDimFloat(entry["z"], fill_value)
        assert unit == "km"
        out_entry["system_time"] = parseHex(entry["sys_time"], fill_value)
        out.append(out_entry)

    return out


def parse_engr_time(time_dict, fill_NaT=None):
    '''
    Parse timestamp information in engineering data
    '''

    out = {}

    rx_match = engr_time_rx.match(time_dict.get('TimeStartDescent', ""))
    if rx_match: 
        out["StartDescent"] = decode_time(rx_match[2], fill_NaT)

    rx_match = engr_time_rx.match(time_dict.get('TimeStartPark', ""))
    if rx_match: 
        out["StartPark"] = decode_time(rx_match[2], fill_NaT)

    rx_match = engr_time_rx.match(time_dict.get('TimeStartProfileDescent', ""))
    if rx_match: 
        out["StartProfileDescent"] = decode_time(rx_match[2], fill_NaT)

    rx_match = engr_time_rx.match(time_dict.get('TimeStartProfile', ""))
    if rx_match: 
        out["StartProfile"] = decode_time(rx_match[2], fill_NaT)

    rx_match = engr_time_rx.match(time_dict.get('TimeStopProfile', ""))
    if rx_match: 
        out["StopProfile"] = decode_time(rx_match[2], fill_NaT)

    rx_match = engr_time_rx.match(time_dict.get('TimeStartTelemetry', ""))
    if rx_match: 
        out["StartTelemetry"] = decode_time(rx_match[2], fill_NaT)

    return out


def parse_discrete(disc_dict, OCR_map=None, fill_value=None, logger=print):
    '''
    Parse discrete CTD samples of the float
    '''
    out = {}
    CTD = []
    Optode = []
    NO3 = []
    pH = []
    FLBB = []
    OCR = []

    meta = { "NSample": parseInt(disc_dict.get("N", fill_value), fill_value) }

    # check available sensors once and for all
    headers_set = set(disc_dict["headers"])

    is_conductivity = False
    is_Aanderaa_optode = False
    is_Sbe83_optode = False
    is_Sbe83_N_optode = False
    is_NO3 = False
    is_pH = False
    is_N_pH = False
    is_FLBB = False
    is_FL2BB = False
    is_SUNA = False
    is_OCR = False
    is_N_OCR = False
    is_tilt = False

    for key in ["p", "t", "s"]:
        try:
            headers_set.remove(key)
        except KeyError:
            logger(f"Discrete data column '{key}' expected but not found.")

    if "c" in headers_set:
        is_conductivity = True
        headers_set.remove("c")
        try:
            headers_set.remove("ct")
        except KeyError:
            logger(f"Discrete data column 'ct' expected but not found")

    if "TPhase" in headers_set:
        is_Aanderaa_optode = True
        headers_set.remove("TPhase")
        for key in ["RPhase", "Topt"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Discrete data column '{key}' expected but not found.")
    elif "Phase" in headers_set:
        is_Sbe83_optode = True
        headers_set.remove("Phase")
        try:
            headers_set.remove("T83")
        except KeyError:
            logger("Discrete data column 'T83' expected but not found.")
    elif "O2ph" in headers_set:
        is_Sbe83_N_optode = True
        headers_set.remove("O2ph")
        try:
            headers_set.remove("O2tV")
        except KeyError:
            logger("Discrete data column 'O2tV' expected but not found.")

    if "no3" in headers_set:
       is_NO3 = True
       headers_set.remove("no3")

    if "pH(V)" in headers_set:
        is_pH = True
        headers_set.remove("pH(V)")
    elif "phVrs" in headers_set:
        is_N_pH = True
        headers_set.remove("phVrs")
        for key in ["phVk", "pHIk", "phIb"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Discrete data column '{key}' expected but not found.")

    if "FSig" in headers_set:
        is_FLBB = True
        headers_set.remove("FSig")
        for key in ["BbSig", "TSig"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Discrete data column '{key}' expected but not found.")
    elif "FSig[0]" in headers_set:
        is_FL2BB = True
        headers_set.remove("FSig[0]")
        for key in ["FSig[1]", "BbSig", "TSig"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Discrete data column '{key}' expected but not found.")
    elif "Mch1" in headers_set:
        is_SUNA = True
        headers_set.remove("Mch1")
        for key in ["Mch2", "Mch3"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Discrete data column '{key}' expected but not found.")           

    if "Ocr[0]" in headers_set:
        is_OCR = True
        headers_set.remove("Ocr[0]")
        for key in ["Ocr[1]", "Ocr[2]", "Ocr[3]"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Discrete data column '{key}' expected but not found.")
    elif "OCRch1" in headers_set:
        is_N_OCR = True
        headers_set.remove("OCRch1")
        for key in ["OCRch2", "OCRch3", "OCRch4"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Discrete data column '{key}' expected but not found.")  

    if "tilt" in headers_set:
        is_tilt = True
        headers_set.remove("tilt")

    for key in headers_set:
        logger(f"Unexpected discrete data column '{key}'")

    if is_OCR or is_N_OCR:
        if OCR_map is None:
            OCR0 = "OCR0"
            OCR1 = "OCR1"
            OCR2 = "OCR2"
            OCR3 = "OCR3"
        else:
            OCR0 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR0"]
            OCR1 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR1"]
            OCR2 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR2"]
            if OCR_map["OCR3"] == "PAR":
                OCR3 = "RAW_DOWNWELLING_PAR"
            else:
                OCR3 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR3"]

    for item in disc_dict["data"]:

        # pressure: always present
        p = parseFloat(item.get("p", fill_value), fill_value)

        # CTD data: always present
        CTD_val = {
            "PRES": p,
            "TEMP": parseFloat(item.get("t", fill_value), fill_value),
            "PSAL": parseFloat(item.get("s", fill_value), fill_value)
        }

        # Rbr sensor also reads conductivity and conductivity-temperature
        if is_conductivity:
            CTD_val |= {
                "conductivity": parseFloat(item.get("c", fill_value), fill_value),
                "conductivity_temp": parseFloat(item.get("ct", fill_value), fill_value)
            }

        CTD.append(CTD_val)

        # Aanderaa optode data
        if is_Aanderaa_optode:
            Optode.append({
                "PRES": p, 
                "TEMP_DOXY": parseFloat(item.get("Topt", fill_value), fill_value),
                "TPhase": parseFloat(item.get("TPhase", fill_value), fill_value),
                "RPhase": parseFloat(item.get("RPhase", fill_value), fill_value)
            })
        # Sbe83 optode data
        elif is_Sbe83_optode:
            Optode.append({
                "PRES": p, 
                "TEMP_DOXY": parseFloat(item.get("T83", fill_value), fill_value),
                "Phase": parseFloat(item.get("Phase", fill_value), fill_value)
            })
        # NAVIS-BGC Sbe83 optode data
        elif is_Sbe83_N_optode:
            Optode.append({
                "PRES": p,
                "O2tV": parseFloat(item.get("O2tV", fill_value), fill_value),
                "Phase": parseFloat(item.get("O2ph", fill_value), fill_value)
            })

        # nitrate
        if is_NO3:
            NO3.append({
                "PRES": p, 
                "nitrate_onboard": parseFloat(item.get("no3", fill_value), fill_value)
            })

        # pH
        if is_pH:
            pH.append({
                "PRES": p, 
                "VRS_PH": parseFloat(item.get("pH(V)", fill_value), fill_value)
            })
        elif is_N_pH:
            pH.append({
                "PRES": p, 
                "VRS_PH": parseFloat(item.get("phVrs", fill_value), fill_value),
                "VK_PH": parseFloat(item.get("phVk", fill_value), fill_value),
                "IK_PH": parseFloat(item.get("pHIk", fill_value), fill_value),
                "IB_PH": parseFloat(item.get("phIb", fill_value), fill_value)
            })


        # Fluorescence
        if is_FLBB:
            FLBB.append({
                "PRES": p, 
                "FLUORESCENCE_CHLA": parseInt(item["FSig"], fill_value), 
                "BETA_BACKSCATTERING700": parseInt(item["BbSig"], fill_value), 
                "temp_signal": parseInt(item["TSig"], fill_value)
            })
        elif is_FL2BB:
            FLBB.append({
                "PRES": p, 
                "FLUORESCENCE_CHLA": parseInt(item["FSig[0]"], fill_value),
                "FLUORESCENCE_CHLA435": parseInt(item["FSig[1]"], fill_value),
                "BETA_BACKSCATTERING700": parseInt(item["BbSig"], fill_value),
                "temp_signal": parseInt(item["TSig"], fill_value)
            })
        elif is_SUNA:
            FLBB.append({
                "PRES": p, 
                "FLUORESCENCE_CHLA": parseInt(item["Mch1"], fill_value),
                "BETA_BACKSCATTERING700": parseInt(item["Mch2"], fill_value),
                "CDOM": parseInt(item["Mch3"], fill_value)
            })

        if is_OCR:
            OCR.append({
                "PRES": p, 
                OCR0: parseHex(item["Ocr[0]"], fill_value), 
                OCR1: parseHex(item["Ocr[1]"], fill_value),
                OCR2: parseHex(item["Ocr[2]"], fill_value), 
                OCR3: parseHex(item["Ocr[3]"], fill_value)
            })
        elif is_N_OCR:
            if is_tilt:
                OCR.append({
                    "PRES": p, 
                    OCR0: parseInt(item["OCRch1"], fill_value), 
                    OCR1: parseInt(item["OCRch2"], fill_value),
                    OCR2: parseInt(item["OCRch3"], fill_value), 
                    OCR3: parseInt(item["OCRch4"], fill_value),
                    "tilt": parseFloat(item["tilt"], fill_value)
                })      
            else:
                OCR.append({
                    "PRES": p, 
                    OCR0: parseInt(item["OCRch1"], fill_value), 
                    OCR1: parseInt(item["OCRch2"], fill_value),
                    OCR2: parseInt(item["OCRch3"], fill_value), 
                    OCR3: parseInt(item["OCRch4"], fill_value)
                })     

        # add remarks to the single park-phase data
        if "parked" in item:
            CTD[-1]["remark"] = "parked sample"
            if is_Aanderaa_optode or is_Sbe83_optode or is_Sbe83_N_optode:
                Optode[-1]["remark"] = "parked sample"
            if is_NO3:
                NO3[-1]["remark"] = "parked sample"
            if is_pH or is_N_pH:
                pH[-1]["remark"] = "parked sample"
            if is_FLBB or is_FL2BB or is_SUNA:
                FLBB[-1]["remark"] = "parked sample"
            if is_OCR or is_N_OCR:
                OCR[-1]["remark"] = "parked sample"

    out["meta"] = meta
    out["CTD"] = CTD
    if Optode:
        out["Optode"] = Optode
    if NO3:
        out["NO3"] = NO3
    if pH:
        out["pH"] = pH
    if FLBB:
        out["FLBB"] = FLBB
    if OCR:
        out["OCR"] = OCR

    return out


def parse_discrete_hires(hires_dict, sort=None, fill_value=None, fill_NaT=None, logger=print):
    '''
    Parse high-resolution CTD samples of the float
    '''

    meta = {}
    trigger = parseDimFloat(hires_dict["trigger"], fill_value)
    meta["trigger"] = { "value": trigger[0], "unit": trigger[1] }
    meta["datetime"] = decode_time(hires_dict["datetime"], fill_NaT)
    meta["instrument"] = hires_dict["instrument"]
    meta["Serial_Number"] = hires_dict["SerNo"]
    meta["NSample"] = parseInt(hires_dict["NSample"], fill_value)

    out = []

    if hires_dict["hex_len"] == 16: # P(4) + T(4) + s(4) + ct(4)

        for item in hires_dict["data"]:

            if item == "0" * 16: continue

            tmp = {}
            tmp["PRES"] = decode_hex(
                item[:4], cut = 0x8000, scalar = 0.1, dp = 1, 
                fill_value = fill_value
            )
            tmp["TEMP"] = decode_hex(
                item[4:8], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            tmp["PSAL"] = decode_hex(
                item[8:12], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            tmp["conductivity_temp"] = decode_hex(
                item[12:16], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            out.append(tmp)

    else:
        logger("Unknown hex length. No entries returned")

    return out, meta


def decode_continuous(cont_dict, sort=None, fill_value=None, fill_NaT=None, logger=print):
    '''
    Parse continuous CTD samples of the float
    '''

    # metadata
    meta = {}

    meta["datetime"] = decode_time(cont_dict["datetime"], fill_NaT)
    meta["instrument"] = cont_dict["instrument"]
    meta["Serial_Number"] = cont_dict["SerNo"]
    meta["NSample"] = parseInt(cont_dict["NSample"], fill_value)
    meta["NBin"] = parseInt(cont_dict["NBin"], fill_value)
    if "assimilation_model" in cont_dict:
        meta["assimilation_model"] = cont_dict["assimilation_model"]


    out = []

    if cont_dict["hex_len"] == 14: # P(4) + T(4) + s(4) + N(2)

        for item in cont_dict["data"]:

            if item == "0" * 14: continue

            tmp = {}
            tmp["PRES"] = decode_hex(
                item[:4], cut = 0x8000, scalar = 0.1, dp = 1, 
                fill_value = fill_value
            )
            tmp["TEMP"] = decode_hex(
                item[4:8], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            tmp["PSAL"] = decode_hex(
                item[8:12], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            tmp["n_samp"] = decode_hex(item[12:], fill_value = fill_value)

            out.append(tmp)

    elif cont_dict["hex_len"] == 18: # P(4) + T(4) + s(4) + ct(4) + N(2)

        for item in cont_dict["data"]:

            if item == "0" * 18: continue

            tmp = {}
            tmp["PRES"] = decode_hex(
                item[:4], cut = 0x8000, scalar = 0.1, dp = 1, 
                fill_value = fill_value
            )
            tmp["TEMP"] = decode_hex(
                item[4:8], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            tmp["PSAL"] = decode_hex(
                item[8:12], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            tmp["conductivity_temp"] = decode_hex(
                item[12:16], cut = 0xf000, scalar = 0.001, dp = 3, 
                fill_value = fill_value
            )
            tmp["n_samp"] = decode_hex(item[16:], fill_value = fill_value)

            out.append(tmp)

    else:
        logger("Unknown hex length. No entries returned")
        return out, meta

    if not sort:
        pass

    elif sort.lower().startswith("asc"):

        out_fill = []
        out_actual = []
        for _x in out:
            if isFillValue(_x["PRES"], fill_value):
                out_fill.append(_x)
            else:
                out_actual.append(_x)
        out_actual.sort(key=lambda x: -x["PRES"])
        out = out_actual + out_fill

    elif sort.lower().startswith("desc"):

        out_fill = []
        out_actual = []
        for _x in out:
            if isFillValue(_x["PRES"], fill_value):
                out_fill.append(_x)
            else:
                out_actual.append(_x)
        out_actual.sort(key=lambda x: x["PRES"])
        out = out_actual + out_fill

    return out, meta


def parse_continuous(cont_list, OCR_map=None, fill_value=None, logger=print):
    '''
    Parse continuous CTD samples of the float
    '''
    out = {}
    CTD = []
    Optode = []
    pH = []
    FLBB = []
    OCR = []

    if not cont_list:
        return {"CTD": []}

    headers_set = list(cont_list[0].keys())

    is_conductivity = False
    is_optode = False
    is_pH = False
    is_MCOMS = False
    is_OCR = False
    is_tilt = False

    for key in ["PRES", "TEMP", "PSAL"]:
        try:
            headers_set.remove(key)
        except KeyError:
            logger(f"Continuous data column '{key}' expected but not found.")

    if "conductivity_temp" in headers_set:
        is_conductivity = True
        headers_set.remove("conductivity_temp")

    if "Phase" in headers_set:
        is_optode = True
        headers_set.remove("Phase")
        for key in ['TEMP_DOXY', 'n_DOXY']:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Continuous data column '{key}' expected but not found.")

    if "pH_V" in headers_set:
        is_pH = True
        headers_set.remove("pH_V")
        try:
            headers_set.remove("n_pH")
        except KeyError:
            logger("Continuous data column 'n_pH' expected but not found.")

    if 'CDOM' in headers_set:
        is_MCOMS = True
        headers_set.remove("CDOM")
        for key in ['FLUORESCENCE_CHLA', 'BETA_BACKSCATTERING700', 'n_ECO']:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Continuous data column '{key}' expected but not found.")

    if "OCR0" in headers_set:
        is_OCR = True
        headers_set.remove("OCR0")
        for key in ["OCR1", "OCR2", "OCR3"]:
            try:
                headers_set.remove(key)
            except KeyError:
                logger(f"Continuous data column '{key}' expected but not found.")

    if "tilt" in headers_set:
        is_tilt = True
        headers_set.remove("tilt")
        try:
            headers_set.remove("tilt_sd")
        except KeyError:
            logger("Continuous data column 'tilt_sd' expected but not found.")

    for key in headers_set:
        logger(f"Unexpected continuous data column '{key}'")

    if is_OCR:
        if OCR_map is None:
            OCR0 = "OCR0"
            OCR1 = "OCR1"
            OCR2 = "OCR2"
            OCR3 = "OCR3"
        else:
            OCR0 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR0"]
            OCR1 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR1"]
            OCR2 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR2"]
            if OCR_map["OCR3"] == "PAR":
                OCR3 = "RAW_DOWNWELLING_PAR"
            else:
                OCR3 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR3"]

    for item in cont_list:

        # pressure, always present
        p = item.get("PRES", fill_value)

        # CTD data: always present
        CTD_val = {
            "PRES": p, 
            "TEMP": item.get("TEMP", fill_value),
            "PSAL": item.get("PSAL", fill_value)
        }

        # Rbr sensor also reads conductivity and conductivity-temperature
        if is_conductivity:
            CTD_val |= {
                "conductivity_temp": item.get("conductivity_temp", fill_value)
            }

        CTD.append(CTD_val)

        # Aanderaa optode data
        if is_optode:
            Optode.append({
                "PRES": p, 
                "TEMP_DOXY": item.get("TEMP_DOXY", fill_value),
                "Phase": item.get("Phase", fill_value),
                "n_DOXY": item.get("n_DOXY", fill_value)
            })

        # pH
        if is_pH:
            pH.append({
                "PRES": p, 
                "VRS_PH": item.get("pH_V", fill_value),
                "n_pH": item.get("n_pH", fill_value)
            })

        if is_MCOMS:
            FLBB.append({
                "PRES": p, 
                "FLUORESCENCE_CHLA": item.get("FLUORESCENCE_CHLA", fill_value), 
                "BETA_BACKSCATTERING700": item.get("BETA_BACKSCATTERING700", fill_value), 
                "CDOM": item("CDOM", fill_value)
            })

        if is_OCR:
            OCR.append({
                "PRES": p, 
                OCR0: item.get("OCR0", fill_value), 
                OCR1: item.get("OCR1", fill_value), 
                OCR2: item.get("OCR2", fill_value), 
                OCR3: item.get("OCR3", fill_value)
            })

    out["CTD"] = CTD
    if Optode:
        out["Optode"] = Optode
    if pH:
        out["pH"] = pH
    if FLBB:
        out["FLBB"] = FLBB
    if OCR:
        out["OCR"] = OCR

    return out


def parse_parked(
    park_dict, meas_type, 
    fill_value=None, fill_NaT=None, logger=print
):
    '''
    Parse parked CTD samples of the float
    '''
    out = {}

    CTD = []
    FLBB = []
    Traj = []

    match meas_type:

        case "ParkPt":

            for item in park_dict:

                p = parseFloat(item["p"], fill_value)
                T = parseFloat(item["t"], fill_value)
                t = decode_time(item["time"], fill_NaT)

                CTD.append({
                    "PRES": p,
                    "TEMP": T,
                    "TIME": t
                })
                Traj.append({
                    "TIME": t,
                    "PRES": p
                })

        case "ParkPts":

            for item in park_dict:

                p = parseFloat(item["p"], fill_value)
                T = parseFloat(item["t"], fill_value)
                s = parseFloat(item["s"], fill_value)
                t = decode_time(item["time"], fill_NaT)

                CTD.append({
                    "PRES": p,
                    "TEMP": T,
                    "PSAL": s,
                    "TIME": t
                })
                Traj.append({
                    "TIME": t,
                    "PRES": p
                })

        case "ParkPtFlbb":

            for item in park_dict:

                p = parseFloat(item["p"], fill_value)
                T = parseFloat(item["t"], fill_value)
                t = decode_time(item["time"], fill_NaT)

                CTD.append({
                    "PRES": p,
                    "TEMP": T,
                    "TIME": t
                })
                Traj.append({
                    "TIME": t,
                    "PRES": p
                })
                if "FSig" in item: # FLBB
                    FLBB.append({
                        "PRES": p,
                        "FLUORESCENCE_CHLA": parseInt(item.get("FSig", fill_value), fill_value),
                        "BETA_BACKSCATTERING700": parseInt(item.get("BbSig", fill_value), fill_value),
                        "temp_signal": parseInt(item.get("TSig", fill_value), fill_value),
                        "TIME": t
                    })
                elif "FSig[0]" in item: # FL2BB
                    FLBB.append({
                        "PRES": p,
                        "FLUORESCENCE_CHLA": parseInt(item.get("FSig[0]", fill_value), fill_value),
                        "FLUORESCENCE_CHLA435": parseInt(item.get("FSig[1]", fill_value), fill_value),
                        "BETA_BACKSCATTERING700": parseInt(item.get("BbSig", fill_value), fill_value),
                        "temp_signal": parseInt(item.get("TSig", fill_value), fill_value),
                        "TIME": t
                    })

        case "NAVIS_ParkPt":

            for item in park_dict:

                p = parseFloat(item["p"], fill_value)
                T = parseFloat(item["t"], fill_value)
                t = decode_UNIX_time(item["UNIX_time"], fill_NaT)

                CTD.append({
                    "PRES": p,
                    "TEMP": T,
                    "TIME": t
                })
                Traj.append({
                    "TIME": t,
                    "PRES": p
                })
                if "Mch1" in item: # SUNA
                    FLBB.append({
                        "PRES": p,
                        "FLUORESCENCE_CHLA": parseInt(item.get("Mch1", fill_value), fill_value),
                        "BETA_BACKSCATTERING700": parseInt(item.get("Mch2", fill_value), fill_value),
                        "CDOM": parseInt(item.get("Mch3", fill_value), fill_value),
                        "TIME": t
                    })

        case _:
            logger("Unknown measurement type. No entries returned")

    if CTD:
        out["CTD"] = CTD
    if Traj:
        out["Traj"] = Traj
    if FLBB:
        out["FLBB"] = FLBB

    return out


def parse_AirCal(air_cal_list, air_cal_type, OCR_map=None, fill_value=None, fill_NaT=None):

    out = {}
    Optode = []
    FLBB = []
    OCR = []

    if air_cal_type == "APEX":

        if "Ocr[0]" in air_cal_list[0]:
            if OCR_map is None:
                OCR0 = "OCR0"
                OCR1 = "OCR1"
                OCR2 = "OCR2"
                OCR3 = "OCR3"
            else:
                OCR0 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR0"]
                OCR1 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR1"]
                OCR2 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR2"]
                if OCR_map["OCR3"] == "PAR":
                    OCR3 = "RAW_DOWNWELLING_PAR"
                else:
                    OCR3 = "RAW_DOWNWELLING_IRRADIANCE" + OCR_map["OCR3"]

        for item in air_cal_list:

            airP = parseInt(item["AirP"], fill_value)
            p = parseFloat(item["p"], fill_value)
            t = decode_time(item["time"], fill_NaT)

            if "RPhase" in item: # Aanderaa optode
                Optode.append({
                    "Pres_air": airP,
                    "PRES": p,
                    "TIME": t,
                    "TEMP_DOXY": parseFloat(item["optodeT"], fill_value),
                    "TPhase": parseFloat(item["TPhase"], fill_value),
                    "RPhase": parseFloat(item["RPhase"], fill_value)
                })
            elif "Phase" in item: # Sbe83 optode
                Optode.append({
                    "Pres_air": airP,
                    "PRES": p,
                    "TIME": t,
                    "TEMP_DOXY": parseFloat(item["Sbe83T"], fill_value),
                    "Phase": parseFloat(item["Phase"], fill_value)
                })

            if "FSig" in item: # FLBB
                FLBB.append({
                    "Pres_air": airP,
                    "PRES": p,
                    "TIME": t,
                    "FLUORESCENCE_CHLA": parseInt(item["FSig"], fill_value),
                    "BETA_BACKSCATTERING700": parseInt(item["BbSig"], fill_value),
                    "temp_signal": parseInt(item["TSig"], fill_value)
                })
            elif "FSig[0]" in item: # FL2BB
                FLBB.append({
                    "Pres_air": airP,
                    "PRES": p,
                    "TIME": t,
                    "FLUORESCENCE_CHLA": parseInt(item["FSig[0]"], fill_value),
                    "FLUORESCENCE_CHLA435": parseInt(item["FSig[0]"], fill_value),
                    "BETA_BACKSCATTERING700": parseInt(item["BbSig"], fill_value),
                    "temp_signal": parseInt(item["TSig"], fill_value)
                })

            if "Ocr[0]" in item: # OCR
                OCR.append({
                    "Pres_air": airP,
                    "PRES": p,
                    "TIME": t,
                    OCR0: parseHex(item["Ocr[0]"], fill_value),
                    OCR1: parseHex(item["Ocr[1]"], fill_value),
                    OCR2: parseHex(item["Ocr[2]"], fill_value),
                    OCR3: parseHex(item["Ocr[3]"], fill_value)
                })

    elif air_cal_type == "NAVIS":

        for item in air_cal_list:

            airP = parseInt(item["pnm"], fill_value)
            p = parseFloat(item["P"], fill_value)
            T = parseFloat(item["T"], fill_value)
            t = decode_UNIX_time(item["UNIX_time"], fill_NaT)

            Optode.append({
                "Pres_air": airP,
                "PRES": p,
                "TIME": t,
                "TEMP": T,
                "Phase": parseFloat(item["O2ph"], fill_value),
                "O2tV": parseFloat(item["O2TV"], fill_value)
            })

    else:
        raise ValueError(f"Unknown air_cal_type '{air_cal_type}'")

    if Optode:
        out["Optode"] = Optode
    if FLBB:
        out["FLBB"] = FLBB
    if OCR:
        out["OCR"] = OCR

    return out


def parse_mission_config(config_dict):
    '''
    Parse mission configuration data

    WARNING: the input dictionary is modified in place and returned
    '''

    if "AtDialCmd" in config_dict:
        rename_key(config_dict["AtDialCmd"], "unit", "remark")
    
    if "AltDialCmd" in config_dict:
        rename_key(config_dict["AltDialCmd"], "unit", "remark")
    
    if "DuraInit" in config_dict:
        rename_key(config_dict["DuraInit"], "unit", "remark")

    if "IsusInit" in config_dict:
         rename_key(config_dict["IsusInit"], "unit", "remark")       


    return config_dict


def parse_engineering_data(engr_list):
    '''
    Parse engineering data

    WARNING: the input list is modified in place and returned
    '''

    for engr_dict in engr_list:
        
        for k, v in engr_dict.items():

            if isinstance(v, dict):
                engr_dict[k] = dict_to_list(v)

    return engr_list


def parse_OCR_map(file):

    out = {}
    need_close = False

    if isinstance(file, io.IOBase):
        infile = file
        need_close = False
    else:
        infile = open(file, "r")
        need_close = True

    try:
        csv_reader = csv.reader(infile)
        top_row = next(csv_reader)
        header = top_row[1:]

        for row in csv_reader:
            out[int(row[0])] = {
                _x : _y for _x, _y 
                in zip(header, row[1:])
            }

    finally:
        if need_close: infile.close()

    return out


def parse_AOML_ID_map(file, logger=print):
    '''
    Construct mapping between internal float ID to AOML ID using the 
    AomlIdMap file
    '''
    out_dict = {}
    Apf_set = set()
    Aoml_set = set()

    if isinstance(file, io.IOBase):
        line_list = file.readlines()
    else:
        with open(file, "r") as infile:
            line_list = infile.readlines()

    for i, line in enumerate(line_list, 1):
        line = line.strip()
        if (not line.startswith("#")) and (not line.startswith("//")):

            entries = line.split()

            try:
                AOML_Id = entries[0]
            except IndexError:
                continue
            try:
                AOML_Id = int(AOML_Id)
            except ValueError:
                logger(f"Line {i}: WARNING: non-integer value AOML ID '{AOML_Id}'")

            if AOML_Id in Aoml_set:
                logger(f"Line {i}: WARNING: multiple occurrence of AOML ID '{AOML_Id}'")
            Aoml_set.add(AOML_Id)

            try:
                Apf_Id = entries[1]
            except IndexError:
                # ignore unassigned numbers
                #logger(f"Line {i}: WARNING: unassigned AOML ID {AOML_Id}")
                continue
            if Apf_Id.startswith("#") or Apf_Id.startswith("//"):
                # ignore unassigned numbers
                #logger(f"Line {i}: WARNING: unassigned AOML ID {AOML_Id}")
                continue

            try:
                Apf_Id = int(Apf_Id)
            except ValueError:
                logger(f"Line {i}: WARNING: non-integer value Apf ID '{Apf_Id}'")

            if Apf_Id in Apf_set:
                logger(f"Line {i}: WARNING: multiple occurrence of Apf ID {Apf_Id}")
            Apf_set.add(Apf_Id)

            out_dict[Apf_Id] = AOML_Id

    return out_dict


def parse_WMO_ID_map(file, logger=print):
    '''
    Construct mapping between internal float ID to WMO ID using the 
    WmoIdMap file
    '''
    out_dict = {}
    Apf_set = set()
    Wmo_set = set()

    if isinstance(file, io.IOBase):
        line_list = file.readlines()
    else:
        with open(file, "r") as infile:
            line_list = infile.readlines()

    for i, line in enumerate(line_list, 1):
        line = line.strip()
        if (not line.startswith("#")) and (not line.startswith("//")):

            entries = line.split()

            try:
                WMO_Id = entries[0]
            except IndexError:
                continue

            try:
                WMO_Id = int(WMO_Id)
            except ValueError:
                logger(f"Line {i}: WARNING: non-integer value WMO ID '{WMO_Id}'")

            if WMO_Id in Wmo_set:
                logger(f"Line {i}: WARNING: multiple occurrence of WMO ID '{WMO_Id}'")
            Wmo_set.add(WMO_Id)

            try:
                Apf_Id = entries[1]
            except IndexError:
                # ignore unassigned numbers
                #logger(f"Line {i}: WARNING: unassigned WMO ID {WMO_Id}")
                continue

            if Apf_Id.startswith("#") or Apf_Id.startswith("//"):
                # ignore unassigned numbers
                #logger(f"Line {i}: WARNING: unassigned WMO ID {WMO_Id}")
                continue

            try:
                Apf_Id = int(Apf_Id)
            except ValueError:
                logger(f"Line {i}: WARNING: non-integer value Apf ID '{Apf_Id}'")

            if Apf_Id in Apf_set:
                logger(f"Line {i}: WARNING: multiple occurrence of Apf ID '{Apf_Id}'")
            Apf_set.add(Apf_Id)

            out_dict[Apf_Id] = WMO_Id

    return out_dict


def parse_dura_science(line, dura_type, fill_value=None, fill_NaT=None, logger=print):

    out = {}

    vals = line.split(",")
    assert len(vals) == 22

    out["CRC"] = vals[0]
    out["ID"] = vals[1]
    out["datetime"] = decode_time(vals[2], fill_NaT)
    out["CTD_depth"] = parseFloat(vals[4], fill_value)
    out["CTD_temp"] = parseFloat(vals[5], fill_value)
    out["CTD_salinity"] = parseFloat(vals[6], fill_value)
    out["sample_counter"] = parseInt(vals[7], fill_value)
    out["power_cycle_counter"] = parseInt(vals[8], fill_value)
    out["error_counter"] = parseInt(vals[9], fill_value)
    out["housing_temp"] = parseFloat(vals[10], fill_value)
    out["housing_humidity"] = parseFloat(vals[11], fill_value)
    out["input_voltage"] = parseFloat(vals[12], fill_value)
    out["input_current"] = parseFloat(vals[13], fill_value)
    out["foobar_pH"] = parseFloat(vals[14], fill_value)
    out["backup_battery_V"] = parseFloat(vals[15], fill_value)
    out["Vrs_mean"] = parseFloat(vals[16], fill_value)
    out["Vrs_stdev"] = parseFloat(vals[17], fill_value)
    out["Vk_mean"] = parseFloat(vals[18], fill_value)
    out["Vk_stdev"] = parseFloat(vals[19], fill_value)
    if dura_type=="MSC3":
        Ik = parseDecimal(vals[20], None)
        if Ik is None:
            out["Ik"] = fill_value
        else:
            Ik_s = count_sigfig(vals[20])
            out["Ik"] = round_to_sigfig(Decimal(1e-9) * Ik, Ik_s)
        Ib = parseDecimal(vals[21], None)
        if Ib is None:
            out["Ib"] = fill_value
        else:
            Ib_s = count_sigfig(vals[21])
            out["Ib"] = round_to_sigfig(Decimal(1e-9) * Ib, Ib_s)
    elif dura_type=="MSC1":
        out["Ik"] = parseFloat(vals[20], fill_value)
        out["Ib"] = parseFloat(vals[21], fill_value)
    else:
        raise ValueError(f'Unknown dura_type "{dura_type}"')

    return out


def parse_isus_science(line, isus_type, fill_value=None, fill_NaT=None, logger=print):

    out = {}
    vals = line.split(",")

    if isus_type in {"MSC1", "MSC3"}:

        assert len(vals) == 26

        out["CRC"] = vals[0]
        out["ID"] = vals[1]
        out["datetime"] = decode_time(vals[2], fill_NaT)
        out["CTD_depth"] = parseFloat(vals[4], fill_value)
        out["CTD_temp"] = parseFloat(vals[5], fill_value)
        out["CTD_salinity"] = parseFloat(vals[6], fill_value)
        out["sample_counter"] = parseInt(vals[7], fill_value)
        out["POR_counter"] = parseInt(vals[8], fill_value)
        out["isus_error_counter"] = parseInt(vals[9], fill_value)
        out["sys_error_counter"] = parseInt(vals[10], fill_value)
        out["housing_temp"] = parseFloat(vals[11], fill_value)
        out["housing_humidity"] = parseFloat(vals[12], fill_value)
        out["input_voltage"] = parseFloat(vals[13], fill_value)
        out["input_current"] = parseFloat(vals[14], fill_value)
        out["max_lamp_intensity"] = parseFloat(vals[15], fill_value)
        out["min_lamp_intensity"] = parseFloat(vals[16], fill_value)
        out["dark_count_mean"] = parseFloat(vals[17], fill_value)
        out["dark_count_stdev"] = parseFloat(vals[18], fill_value)
        out["isus_salinity"] = parseFloat(vals[19], fill_value)
        out["isus_nitrate"] = parseFloat(vals[20], fill_value)
        out["fit_error"] = parseFloat(vals[21], fill_value)
        out["data_pixel_begin"] = parseInt(vals[22], fill_value)
        out["data_pixel_end"] = parseInt(vals[23], fill_value)
        out["dark_count_seawater"] = parseFloat(vals[25], fill_value)

        hex_str = vals[24]
        packed = [parseHex(hex_str[i:i+4], fill_value) for i in range(0, len(hex_str), 4)]
        assert len(packed) == out["data_pixel_end"] - out["data_pixel_begin"] + 1

        out["packed_data"] = packed

    elif isus_type == "SUNA":

        assert len(vals) == 26

        out["CRC"] = vals[0]
        out["ID"] = vals[1]
        out["datetime"] = decode_time(vals[2], fill_NaT)
        out["CTD_depth"] = parseFloat(vals[4], fill_value)
        out["CTD_temp"] = parseFloat(vals[5], fill_value)
        out["CTD_salinity"] = parseFloat(vals[6], fill_value)
        out["sample_counter"] = parseInt(vals[7], fill_value)
        out["power_cycle_counter"] = parseInt(vals[8], fill_value)
        out["error_counter"] = parseInt(vals[9], fill_value)
        out["internal_temp"] = parseFloat(vals[10], fill_value)
        out["spectrometer_temp"] = parseFloat(vals[11], fill_value)
        out["internal_humidity"] = parseFloat(vals[12], fill_value)
        out["input_voltage"] = parseFloat(vals[13], fill_value)
        out["input_current"] = parseFloat(vals[14], fill_value)
        out["ref_detector_mean"] = parseFloat(vals[15], fill_value)
        out["ref_detector_stdev"] = parseFloat(vals[16], fill_value)
        out["dark_count_mean"] = parseFloat(vals[17], fill_value)
        out["dark_count_stdev"] = parseFloat(vals[18], fill_value)
        out["isus_salinity"] = parseFloat(vals[19], fill_value)
        out["isus_nitrate"] = parseFloat(vals[20], fill_value)
        out["fit_error"] = parseFloat(vals[21], fill_value)
        out["data_pixel_begin"] = parseInt(vals[22], fill_value)
        out["data_pixel_end"] = parseInt(vals[23], fill_value)
        out["dark_count_seawater"] = parseFloat(vals[25], fill_value)

        hex_str = vals[24]
        packed = [parseHex(hex_str[i:i+4], fill_value) for i in range(0, len(hex_str), 4)]
        assert len(packed) == out["data_pixel_end"] - out["data_pixel_begin"] + 1

        out["packed_data"] = packed

    else:
        raise ValueError(f'Unknown isus_type "{isus_type}"')

    return out


def log_extractor(log, fill_value = None):

    fall = []
    rise = []
    piston = []
    
    for entry in log:

        match entry["call"].strip().lower():
            
            case "descent":

                rx_match = log_descent_rx.match(entry["message"])
                if rx_match:
                    pres = float(rx_match[1])
                    fall.append({
                        "TIME": entry["datetime"], 
                        "PRES": pres, 
                        "description": "Descent"
                    })

            case "godeep":
            
                rx_match = log_go_deep_rx.match(entry["message"])
                if rx_match:
                    pres = float(rx_match[1])
                    rise.append({
                        "TIME": entry["datetime"], 
                        "PRES": pres, 
                        "description": "Sequence point"
                    })

            case "profileinit":

                rx_match = log_profileinit_rx.match(entry["message"])
                if rx_match:
                    pres = float(rx_match[1])
                    rise.append({
                        "TIME": entry["datetime"], 
                        "PRES": pres, 
                        "description": "Profile Init"
                    })
            
            case "profile":

                rx_match = log_profile_rx.match(entry["message"])
                if rx_match:
                    pres = float(rx_match[1])
                    rise.append({
                        "TIME": entry["datetime"], 
                        "PRES": pres, 
                        "description": "Profile"
                    })

            case "pistonmoveabswto":
                
                rx_match = log_pistonmove_rx.match(entry["message"])
                if rx_match:
                    pstart = int(rx_match[1])
                    ptarget = int(rx_match[2])
                    pend = int(rx_match[3])
                    current = float(rx_match[6])
                    voltage = float(rx_match[5])
                    time = int(rx_match[4])
                    piston.append({
                        "TIME": entry["datetime"],
                        "piston_start": pstart, 
                        "piston_target": ptarget, 
                        "piston_end": pend,
                        "current": current, 
                        "voltage": voltage, 
                        "duration": time
                    })

            case "buoyancyadjustabswto":

                rx_match = log_pistonmove_rx.match(entry["message"])
                if rx_match:
                    pstart = int(rx_match[1])
                    ptarget = int(rx_match[2])
                    pend = int(rx_match[3])
                    current = float(rx_match[6])
                    voltage = float(rx_match[5])
                    time = int(rx_match[4])
                    piston.append({
                        "TIME": entry["datetime"],
                        "piston_start": pstart, 
                        "piston_target": ptarget, 
                        "piston_end": pend,
                        "current": current, 
                        "voltage": voltage, 
                        "duration": time
                    })

            case "buoyancyadjustml":

                rx_match = log_pistonmove_ml_rx.match(entry["message"])

                if rx_match:
                    pstart = int(rx_match[1])
                    padjust = float(rx_match[2])
                    punit = rx_match[3]
                    current = float(rx_match[6])
                    voltage = float(rx_match[5])
                    time = int(rx_match[4])
                    piston.append({
                        "TIME": entry["datetime"],
                        "piston_start": pstart, 
                        "piston_adjust": { "value": padjust, "unit": punit },
                        "current": current, 
                        "voltage": voltage, 
                        "duration": time
                    })

    return {"Fall": fall, "Rise": rise, "Piston": piston}


#### conglomerate functions

def msg_tokenizer(file, logger=lambda x: print("[MSG] " + x)):
    '''
    "Tokenizer" for .msg files. Given a filename sans the .msg extension, 
    read the file and parse it into a dictionary of strings. Keep track of any 
    lines that have not been parsed or any keys that are overwritten
    '''

    out = {} # output dictionary
    stage = 0
    EOT_cnt = 0
    mission_config = {}
    engineering_data = []
    engineering_sect = {}
    gps_sect = {}
    iridium_sect = {}

    # read the entire file at once
    if isinstance(file, io.IOBase):
        lines = file.readlines()
    else:
        with open(file, "r") as infile:
            lines = infile.readlines()

    lines_iter = iter(lines)

    try:
        # parse line by line
        line = next(lines_iter).rstrip()
        while True:

            if line.strip() == "<EOT>":
                if engineering_sect:
                    engineering_data.append(engineering_sect)
                    engineering_sect = {}
                if gps_sect:
                    if "gps" not in out:
                        out["gps"] = []
                    out["gps"].append(gps_sect)
                    gps_sect = {}
                if iridium_sect:
                    if "Iridium" not in out:
                        out["Iridium"] = []
                    out["Iridium"].append(iridium_sect)
                    iridium_sect = {}
                EOT_cnt += 1

            # mission config lines
            elif line.startswith("$"):

                # bulk of mission configuration
                if (rx_match := mission_params_rx.match(line)):
                    key = rx_match[1]
                    if key in mission_config:
                        logger('Duplicated key: "' + key + '"')
                    if stage != 1:
                        logger('Mission parameter at wrong stage:' + line)
                    if rx_match[3] is None:
                        mission_config[key] = { "value": rx_match[2] }
                    else:
                        mission_config[key] = { "value": rx_match[2], "unit": rx_match[3] }

                # TOP of mission configuration
                elif (rx_match := mission_config_rx.match(line)):
                    if "model" in mission_config:
                        logger('Duplicated key: "mission_config"')
                    stage = 1
                    mission_config["model"] = { "value": rx_match[1] }
                    mission_config["Id"] = { "value": rx_match[2] }
                    if rx_match[3] and rx_match[3].strip():
                        mission_config["FwType"] = { "value": rx_match[3].strip() }
                    mission_config["FwRev"] = { "value": rx_match[4] }

                # skip SBD MSG generator header
                elif (line.startswith("$ SBD MSG Generator")):
                    pass

                # skip empty revision information
                elif (line.startswith("$ $Revision$ $Date$")):
                    pass

                # record binary file input and text file output for SBD floats
                elif (rx_match := msg_gen_rx.match(line)):
                    out["bin_msg_file:"] = rx_match[1]
                    out["msg_file:"] = rx_match[2]

                # profile terminated line for BGC floats
                elif (rx_match := profile_terminated_rx.match(line)):
                    if "profile_terminated" in out:
                        logger('Duplicated key: "profile_terminated"')
                    out["profile_terminated"] = {
                        "FloatId": rx_match[1], 
                        "ProfileID": rx_match[2], 
                        "time": rx_match[3]
                    }

                # discrete sample processing
                elif (rx_match := discrete_sample_rx.match(line)):
                    stage = 2
                    if "discrete_samples" in out:
                        logger('Duplicated key: "discrete_samples"')
                    
                    discrete = {"N": rx_match[1]}
                    data = []

                    # reading header of discrete samples
                    line = next(lines_iter).rstrip()
                    if line.startswith("$"):
                        headers = line.split()[1:]
                        line = next(lines_iter).rstrip()
                    else:
                        headers = []

                    # reading discrete samples
                    while disc_line_rx.match(line):
                        n = len(headers)
                        values = line.split(maxsplit=n)
                        entry = {}
                        for _i, _name in enumerate(headers):
                            entry[_name] = values[_i]
                        if line.strip().endswith("(Park Sample)"):
                            entry["parked"] = True
                        data.append(entry)
                        line = next(lines_iter).rstrip()

                    if data:
                        # pack the results
                        discrete["headers"] = headers
                        discrete["data"] = data
                        out["discrete_samples"] = discrete

                    # rewind one element
                    lines_iter = itertools.chain([line], lines_iter)

                # The end of missing config section
                elif line.strip() == "$":
                    if stage == 1:
                        stage = 2 # single '$' indicates that mission parameters record ended

                else:
                    logger('Not decoded: "' + line + '"')

            elif line.startswith("#"):

                # alternative start of continuous profile
                if (rx_match := cont_assim_rx.match(line)):

                    if "cont_samples" in out:
                        out["cont_samples"] |= {"assimilation_model": rx_match[1]}
                    else:
                        out["cont_samples"] = {"assimilation_model": rx_match[1]}

                # Start of continuous profile
                elif (rx_match := cont_header_rx.match(line)):

                    if ("cont_samples" in out) and ("data" in out["cont_samples"]):
                        logger('Duplicated key: "cont_samples"')

                    if stage != 2:
                        logger('Science data at wrong stage:' + line)
                        
                    continuous = {
                        "datetime": rx_match[1],
                        "instrument": rx_match[2],
                        "SerNo": rx_match[3], 
                        "NSample": rx_match[4], 
                        "NBin": rx_match[5]
                    }
                    data = []

                    line = next(lines_iter).rstrip()

                    # detect the length of hex data
                    rx_match = cont_data_rx.match(line)
                    continuous["hex_len"] = len(rx_match[1])
                    
                    while (rx_match := cont_data_rx.match(line)):

                        if (k := rx_match[2]) is not None:
                            for _i in range(int(k)):
                                data.append(rx_match[1])
                        else:
                            data.append(rx_match[1])
                        
                        line = next(lines_iter).rstrip()

                    # pack the result
                    continuous["data"] = data

                    if "cont_samples" in out:
                        out["cont_samples"] |= continuous
                    else:
                        out["cont_samples"] = continuous

                    # rewind one element
                    lines_iter = itertools.chain([line], lines_iter)

                # start of hi-res discrete sample
                elif (rx_match := discrete_hires_rx.match(line)):

                    if "hires_discrete_samples" in out:
                        logger('Duplicated key: "hires_discrete_samples"')

                    if stage != 2:
                        logger('Science data at wrong stage:' + line)

                    discrete_hires = {"trigger": rx_match[1]}

                    # next line: Datetime, Nsample, and NBin
                    line = next(lines_iter).rstrip()
                    if (rx_match := discrete_hires_rx2.match(line)):

                        discrete_hires |= {
                            "datetime": rx_match[1],
                            "instrument": rx_match[2],
                            "SerNo": rx_match[3], 
                            "NSample": rx_match[4]
                        }

                        data = []

                        line = next(lines_iter).rstrip()

                        # detect the length of hex data
                        rx_match = cont_data_rx.match(line)
                        discrete_hires["hex_len"] = len(rx_match[1])
                    
                        while (rx_match := cont_data_rx.match(line)):

                            if (k := rx_match[2]) is not None:
                                for _i in range(int(k)):
                                    data.append(rx_match[1])
                            else:
                                data.append(rx_match[1])
                        
                            line = next(lines_iter).rstrip()
                        
                        # pack the result
                        discrete_hires["data"] = data

                        if "hires_discrete_samples" in out:
                            out["hires_discrete_samples"] |= discrete_hires
                        else:
                            out["hires_discrete_samples"] = discrete_hires

                    lines_iter = itertools.chain([line], lines_iter)


                # Start of GPS information
                elif (rx_match := gps_header_rx.match(line)):

                    stage = 3 # gps data marks the start of engineering data section

                    if gps_sect:
                        logger('Duplicated key: "gps"')

                    line = next(lines_iter).rstrip()
                    if line.startswith("#"):
                        line = next(lines_iter).rstrip()
                    values = line.split()
                    gps_sect = { 
                        "lon": values[1], "lat": values[2], 
                        "time": values[3] + " " + values[4],
                        "nsat": values[5], "t_fix": rx_match[1]
                    }

                # Skip error message regarding GPS fix
                elif line.startswith("# Attempt to get GPS fix failed"):
                    pass

                elif discrete_empty_rx.match(line.strip()):
                    pass # OK to skip line

                else:
                    logger('Not decoded: "' + line + '"')


            elif line.startswith("Iridium"):

                stage = 3 # Iridium data marks the start of engineering data section

                if (rx_match := irid_geo_rx.match(line)):
                    geo = {"x": rx_match[1], "y": rx_match[2], "z": rx_match[3], "sys_time": rx_match[4]}
                    if {"x", "y", "z", "sys_time"} & iridium_sect.keys():
                        logger('Duplicated key: "Iridium"')
                    iridium_sect |= geo

                elif (rx_match := irid_fix_rx.match(line)):
                    fix = {
                        "lon": rx_match[1], "lat": rx_match[2], 
                        "epoch": rx_match[3], "time": rx_match[4]
                    }
                    if {"lon", "lat", "time", "epoch"} & iridium_sect.keys():
                        logger('Duplicated key: "Iridium"')
                    iridium_sect |= fix

                else:
                     logger('Not decoded: "' + line + '"')

            elif (header := custom_header_rx.match(line)):
                custom_header = ["UNIX_time"] + header[1].split()

                line = next(lines_iter).rstrip()

                if parkPPtM_rx.match(line):
                    while(rx_match := parkPPtM_rx.match(line)):

                        PPtM = {custom_header[0]: rx_match[1]}
                        for key, val in zip(custom_header[1:], rx_match[2].split()):
                            PPtM[key] = val

                        if "ParkPt" in out:
                            out["ParkPt"].append(PPtM)
                        else:
                            out["ParkPt"] = [ PPtM ]

                        line = next(lines_iter).rstrip()

                elif air_cal_rx2.match(line):
                    while rx_match := air_cal_rx2.match(line):

                        air_cal = {"type": rx_match[1], custom_header[0]: rx_match[2]}
                        for key, val in zip(custom_header[1:], rx_match[3].split()):
                            air_cal[key] = val

                        if "AirCal" in out:
                            out["AirCal"].append(air_cal)
                        else:
                            out["AirCal"] = [ air_cal ]

                        line = next(lines_iter).rstrip()

                else:
                    logger('Field header with no data followed:' + custom_header)

                # rewind one element
                lines_iter = itertools.chain([line], lines_iter)

            # Engineering data
            elif "=" in line and stage == 3:

                if (rx_match := engr_rx.match(line)):
                    if rx_match[1] in engineering_sect:
                        logger('Duplicated key:"' + rx_match[1] + '"')

                    engineering_sect[rx_match[1]] = rx_match[2]

                elif (rx_match := engr_array_rx.match(line)):
                    if rx_match[1] in engineering_sect:
                        if rx_match[2] in engineering_sect[rx_match[1]]:
                            logger('Duplicated key:"' + rx_match[1] + '"')
                        engineering_sect[rx_match[1]] |= {int(rx_match[2]): rx_match[3]}
                    else:
                        engineering_sect[rx_match[1]] = {int(rx_match[2]): rx_match[3]}

                else:
                    logger('Not decoded: "' + line + '"')

            # Parked data (Core float)
            elif (rx_match := parkpt_rx.match(line)):
                parkpt = {"time": rx_match[1], "epoch": rx_match[2]}
                nums = rx_match[3].split()
                if len(nums) == 3: # mtime + p + t
                    parkpt |= { "mtime": nums[0],
                        "p": nums[1], "t": nums[2]
                    }
                else:
                    logger("Unrecognized entry length in 'ParkPt' entry")
                if "ParkPt" in out:
                    out["ParkPt"].append(parkpt)
                else:
                    out["ParkPt"] = [ parkpt ]

            # Parked data (Core float; PTS variant)
            elif (rx_match := parkpts_rx.match(line)):
                parkpts = {"time": rx_match[1], "epoch": rx_match[2]}
                nums = rx_match[3].split()
                if len(nums) == 4: # mtime + p + t + s
                    parkpts |= { "mtime": nums[0],
                        "p": nums[1], "t": nums[2], "s": nums[3]
                    }
                else:
                    logger("Unrecognized entry length in 'ParkPts' entry")
                if "ParkPts" in out:
                    out["ParkPts"].append(parkpts)
                else:
                    out["ParkPts"] = [ parkpts ]

            # Parked data (Floats with FLBB)
            elif (rx_match := parkptflbb_rx.match(line)):
                parkpt = {"time": rx_match[1], "epoch": rx_match[2]}
                nums = rx_match[3].split()
                if len(nums) == 6: # FLBB
                    parkpt |= {"mtime": nums[0],
                        "p": nums[1], "t": nums[2], 
                        "FSig": nums[3], "BbSig": nums[4], "TSig": nums[5]
                    }
                elif len(nums) == 7: # FL2BB
                    parkpt |= {"mtime": nums[0],
                        "p": nums[1], "t": nums[2], 
                        "FSig[0]": nums[3], "FSig[1]": nums[4],
                        "BbSig": nums[5], "TSig": nums[6]
                    }
                else:
                    logger("Unrecongized entry length in 'ParkPtFlbb' entry")
                if "ParkPtFlbb" in out:
                    out["ParkPtFlbb"].append(parkpt)
                else:
                    out["ParkPtFlbb"] = [ parkpt ]

            # Optode air calibration (Aanderaa)
            elif (rx_match := air_cal_rx.match(line)):
                cal_type = rx_match[1]
                nums = rx_match[4].split()
                air_cal = {"type": cal_type,
                    "time": rx_match[2], "epoch": rx_match[3]
                }
                match cal_type:

                    case 'Optode':

                        match len(nums):
                            case 9: # p(2) + Optode (3) + FL2BB (4)
                                air_cal |= {
                                    "AirP": nums[0], "p": nums[1], "optodeT": nums[2],
                                    "TPhase": nums[3], "RPhase": nums[4],
                                    "FSig[0]": nums[5], "FSig[1]": nums[6],
                                    "BbSig": nums[7], "TSig": nums[8]
                                }
                            case 12: # p(2) + Optode(3) + FLBB(3) + OCR(4)
                                air_cal |= {
                                    "AirP": nums[0], "p": nums[1], "optodeT": nums[2],
                                    "TPhase": nums[3], "RPhase": nums[4],
                                    "FSig": nums[5], "BbSig": nums[6], "TSig": nums[7],
                                    "Ocr[0]": nums[8], "Ocr[1]": nums[9],
                                    "Ocr[2]": nums[10], "Ocr[3]": nums[11]
                                }
                            case _:
                                logger("Unknown in-air calibration data format")

                    case 'Sbe83':

                        match len(nums):
                            case 4: # p(2) + Sbe83(2)
                                air_cal |= {
                                    "AirP": nums[0], "p": nums[1],
                                    "Sbe83T": nums[2], "Phase": nums[3]
                                }
                            case 8: # p(2) + Sbe(2) + OCR(4)
                                air_cal |= {
                                    "AirP": nums[0], "p": nums[1],
                                    "Sbe83T": nums[2], "Phase": nums[3],
                                    "FSig[0]": nums[4], "FSig[1]": nums[5],
                                    "BbSig": nums[6], "TSig": nums[7]
                                }
                            case _:
                                logger("Unknown in-air calibration data format")

                    case _:
                        logger(f'Unknown in-air calibrate type "{cal_type}"')

                if "AirCal" in out:
                    out["AirCal"].append(air_cal)
                else:
                    out["AirCal"] = [ air_cal ]

            elif line.strip() == "":
                pass # OK to skip line
                
            elif parkpt_empty_rx.search(line.strip()):
                pass # OK to skip line

            else:
                logger('Not decoded: "' + line + '"')

            line = next(lines_iter).rstrip()

    except StopIteration:
        if engineering_sect:
            engineering_data.append(engineering_sect)
            engineering_sect = {}
            logger('Engineering data after last "<EOT>"')
        if gps_sect:
            if "gps" not in out:
                out["gps"] = []
            out["gps"].append(gps_sect)
            gps_sect = {}
            logger('GPS data after last "<EOT>"')
        if iridium_sect:
            if "Iridium" not in out:
                out["Iridium"] = []
            out["Iridium"].append(iridium_sect)
            iridium_sect = {}
            logger('Iridium data after last "<EOT>"')

    # consolidate data
    out["mission_config"] = mission_config
    out["engineering_data"] = engineering_data

    # EOT check
    if EOT_cnt == 0:
        logger('"<EOT>" missing')
    elif EOT_cnt > 1:
        logger('More than 1 "<EOT>" found')

    return out


def log_tokenizer(
    file, fill_value=None, fill_NaT=None, 
    logger=lambda x: print("[LOG] " + x)
):
    '''
    "Tokenizer" (actually, data is lightly parsed) for .log file
    Given a filename sans the .log extension, read the file and parse 
    it into an array of dictionary. Within each dictionary, the datetime
    and mission time are decoded while the calling function and the 
    message are kept as string. Keep track of any lines that have not 
    been parsed
    '''

    out_list = []

    out = [] # output list
    EOT_cnt = 0

    # read the entire file at once
    if isinstance(file, io.IOBase):
        lines = file.readlines()
    else:
        with open(file, "r") as infile:
            lines = infile.readlines()

    for line in lines:

        if (rx_match := log_rx.match(line)):

            entry = {
                "datetime": decode_time(rx_match[1], fill_NaT), 
                "mission_time": parseInt(rx_match[2], fill_value), 
                "call": rx_match[3], 
                "message": rx_match[4]
            }

            out.append(entry)

        elif (rx_match := log_rx2.match(line)):
            entry = {
                "datetime": decode_time(rx_match[1], fill_NaT),
                "call": rx_match[2],
                "message": rx_match[3]
            }
            out.append(entry)

        elif line.strip() == "<EOT>":
            EOT_cnt += 1
            out_list.append(out)
            out = []

        elif line.strip() == "":
            pass

        else:
            logger('Not decoded: "' + line + '"')

    # append the last record that possibly has no <EOT>
    if out:
        out_list.append(out)
        logger("Data found after the end of last <EOT>")

    # EOT check
    if EOT_cnt == 0:
        logger('"<EOT>" missing')
    elif EOT_cnt > 1:
        logger('More than 1 "<EOT>" found')

    # pick the log section to output
    num_out = len(out_list)
    if num_out == 1:
        out = out_list[0]
    elif num_out == 0:
        out = []
    else:
        # find the longest record
        out_lens = [len(_x) for _x in out_list]
        max_len = 0
        max_idx = 0
        for (_i, _x) in enumerate(out_lens):
            if _x > max_len:
                max_idx = _i
                max_len = _x
        out = out_list[max_idx]

    return out


def dura_tokenizer(
    file, dura_type=None, fill_value=None, fill_NaT=None, 
    logger=lambda x: print("[DURA] " + x)
):

    out_list = []
    out = {} # output dictionary
    stage = 0
    EOP_cnt = 0
    EOT_cnt = 0
    engr_header = {}
    engr_footer = {}
    engr_dict = {}
    sci_data = []

    # read the entire file at once
    if isinstance(file, io.IOBase):
        lines = file.readlines()
    else:
        with open(file, "r") as infile:
            lines = infile.readlines()

    lines_iter = iter(lines)

    try:
        # parse line by line
        line = next(lines_iter).rstrip()
        while True:

            if (rx_match := dura_engr_rx.match(line)):

                key = " ".join(rx_match[1].split())
                val = rx_match[2].strip()

                if stage != 1 and stage != 3:
                    logger(f'Engineering data at the wrong stage (={stage})')
                if key in engr_dict:
                    logger(f'Duplicated engineering data key: "{key}"')
                engr_dict[key] = val

            elif line.startswith("0x"):

                if dura_type is None:
                    if "MSC3 Info" in engr_dict:
                        dura_type = "MSC3"
                    elif engr_dict.get("Application Name", "") == "APF_MAIN.C":
                        dura_type = "MSC1"
                    else:
                        dura_type = "unknown"

                if stage == 1:
                    stage = 2

                if stage != 2:
                    logger(f'Science data at the wrong stage (={stage})')

                sci_data.append(
                    parse_dura_science(line, dura_type, fill_value, fill_NaT, logger)
                )

            elif (rx_match := dura_header_rx.match(line)):

                if "Id" in engr_dict:
                    logger('Duplicated key: "Id"')
                if stage != 0:
                    logger(f"Header at the wrong stage (={stage})")
                stage = 1 # advance stage for next line
                engr_dict["Id"] = parseInt(rx_match[1], fill_value)
                engr_dict["ProfileId"] = parseInt(rx_match[2], fill_value)
                engr_dict["Timestamp"] = decode_time(rx_match[3], fill_NaT)

            elif (rx_match := dura_EOP_rx.match(line)):
                EOP_cnt += 1
                engr_header = engr_dict
                engr_dict = {}
                engr_dict["Id"] = parseInt(rx_match[1], fill_value)
                engr_dict["ProfileId"] = parseInt(rx_match[2], fill_value)
                engr_dict["Timestamp"] = decode_time(rx_match[3], fill_NaT)
                stage = 3 # advance stage

            elif line.strip() == "":
                pass

            elif line.strip() == "# No error records to log.":
                pass

            elif line.strip() == "<EOT>":

                EOT_cnt += 1
                stage = 0

                engr_footer = engr_dict
                out["science_data"] = sci_data
                out["engineering_header"] = engr_header
                out["engineering_footer"] = engr_footer
                out_list.append(out)
                out = {}
                engr_header = {}
                engr_footer = {}
                engr_dict = {}
                sci_data = []

            else:
                logger('Not decoded: "' + line + '"')

            line = next(lines_iter).rstrip()

    except StopIteration:
        if sci_data:
            logger('Science data found after the last "<EOT>"')
        if engr_dict or engr_header or engr_footer:
            logger('Engineering data found after the last "<EOT>"')
        if sci_data or engr_dict or engr_header or engr_footer:
            if engr_header:
                engr_footer = engr_dict
            else:
                engr_header = engr_dict
            out["science_data"] = sci_data
            out["engineering_header"] = engr_header
            out["engineering_footer"] = engr_footer
            out_list.append(out)
            engr_header = {}
            engr_footer = {}
            engr_dict = {}
            sci_data = []

    # EOT check
    if EOT_cnt == 0:
        logger('"<EOT>" missing')
    elif EOT_cnt > 1:
        logger('More than 1 "<EOT>" found')

    # pick the dura section to output
    num_out = len(out_list)
    if num_out == 1:
        out = out_list[0]
    elif num_out == 0:
        out = []
    else:
        # find the longest science record
        out_lens = [len(_x.get("science_data", [])) for _x in out_list]
        max_len = 0
        max_idx = 0
        for (_i, _x) in enumerate(out_lens):
            if _x > max_len:
                max_idx = _i
                max_len = _x
        out = out_list[max_idx]

    return out


def isus_tokenizer(
    file, isus_type=None, fill_value=None, fill_NaT=None, 
    logger=lambda x: print("[ISUS] " + x)
):

    out_list = []
    out = {} # output dictionary
    stage = 0
    EOP_cnt = 0
    EOT_cnt = 0
    engr_header = {}
    engr_footer = {}
    engr_dict = {}
    sci_data = []

    # read the entire file at once
    if isinstance(file, io.IOBase):
        lines = file.readlines()
    else:
        with open(file, "r") as infile:
            lines = infile.readlines()

    lines_iter = iter(lines)

    try:
        # parse line by line
        line = next(lines_iter).rstrip()
        while True:

            if (rx_match := dura_engr_rx.match(line)):

                key = " ".join(rx_match[1].split())
                val = rx_match[2].strip()

                if stage != 1 and stage != 3:
                    logger(f'Engineering data at the wrong stage (={stage})')
                if key in engr_dict:
                    logger(f'Duplicated engineering data key: "{key}"')
                engr_dict[key] = val

            elif line.startswith("0x"):

                if stage == 1:
                    stage = 2
                if stage != 2:
                    logger(f'Science data at the wrong stage (={stage})')
                    stage = 2

                if isus_type is None:
                    if "MSC3 Info" in engr_dict:
                        isus_type = "MSC3"
                    elif "SUNA Serial Number" in engr_dict:
                        isus_type = "SUNA"
                    elif engr_dict.get("Application Name", "") == "APF_MAIN.C":
                        isus_type = "MSC1"
                    else:
                        isus_type = "unknown"

                sci_data.append(parse_isus_science(line, isus_type, fill_value, fill_NaT, logger))

            elif (rx_match := dura_header_rx.match(line)):

                if "Id" in engr_dict:
                    logger('Duplicated key: "Id"')
                if stage != 0:
                    logger(f"Header at the wrong stage (={stage})")
                stage = 1 # advance stage for next line
                engr_dict["Id"] = parseInt(rx_match[1], fill_value)
                engr_dict["ProfileId"] = parseInt(rx_match[2], fill_value)
                engr_dict["Timestamp"] = decode_time(rx_match[3], fill_NaT)

            elif (rx_match := dura_EOP_rx.match(line)):
                EOP_cnt += 1
                engr_header = engr_dict
                engr_dict = {}
                engr_dict["Id"] = parseInt(rx_match[1], fill_value)
                engr_dict["ProfileId"] = parseInt(rx_match[2], fill_value)
                engr_dict["Timestamp"] = decode_time(rx_match[3], fill_NaT)
                stage = 3 # advance stage

            elif line.strip() == "":
                pass

            elif line.strip() == "# No error records to log.":
                pass

            elif line.strip() == "<EOT>":
                EOT_cnt += 1
                stage = 0

                engr_footer = engr_dict
                out["science_data"] = sci_data
                out["engineering_header"] = engr_header
                out["engineering_footer"] = engr_footer
                out_list.append(out)
                out = {}
                engr_header = {}
                engr_footer = {}
                engr_dict = {}
                sci_data = []

            else:
                logger('Not decoded: "' + line + '"')

            line = next(lines_iter).rstrip()

    except StopIteration:
        if sci_data:
            logger('Science data found after the last "<EOT>"')
        if engr_dict or engr_header or engr_footer:
            logger('Engineering data found after the last "<EOT>"')
        if sci_data  or engr_dict or engr_header or engr_footer:
            if engr_header:
                engr_footer = engr_dict
            else:
                engr_header = engr_dict
            out["science_data"] = sci_data
            out["engineering_header"] = engr_header
            out["engineering_footer"] = engr_footer
            out_list.append(out)
            out = {}
            engr_header = {}
            engr_footer = {}
            engr_dict = {}
            sci_data = []

    # EOT check
    if EOT_cnt == 0:
        logger('"<EOT>" missing')
    elif EOT_cnt > 1:
        logger('More than 1 "<EOT>" found')

    # pick the isus section to output
    num_out = len(out_list)
    if num_out == 1:
        out = out_list[0]
    elif num_out == 0:
        out = []
    else:
        # find the longest science record
        out_lens = [len(_x.get("science_data", [])) for _x in out_list]
        max_len = 0
        max_idx = 0
        for (_i, _x) in enumerate(out_lens):
            if _x > max_len:
                max_idx = _i
                max_len = _x
        out = out_list[max_idx]

    return out


def cp_decoder(
    file, sort=None, fill_value=None, fill_NaT=None, 
    logger=lambda x: print("[CP] " + x)
):

    out_list = []
    out = {}
    stage = 0
    EOT_cnt = 0
    meta_dict = {}
    sci_data = []

    # read the entire file at once
    if isinstance(file, io.IOBase):
        lines = file.readlines()
    else:
        with open(file, "r") as infile:
            lines = infile.readlines()

    lines_iter = iter(lines)

    try:
        # parse line by line
        line = next(lines_iter).rstrip()
        while True:

            if (rx_match := cont_data_rx.match(line)):

                if stage == 1:
                    stage = 2

                if stage != 2:
                    logger("Packed data at the wrong stage")
                
                data = {}
                hex_str = rx_match[1]
                n = len(hex_str)

                if n == 86 or n == 78: 
                    # P(4) + T(4) + S(4) + N(2) + O2_ph(6) + O2_V(6) + O2_N(2) + 
                    # FL(6) + BB(6) + CD(6) + FLBB_N(2) + OCR(6 * 4) + OCR_N(2) +
                    # tilt(2) + Dtilt(2) + [ pH_V(6) + pH_N(2) ]

                    # skip if line has no information
                    if hex_str == "00000000000000FFFFFFFFFFFF00FFFFFFFFFFFFFFFFFF00FFFFFFFFFFFFFFFFFFFFFFFF00FFFF":
                        continue

                    n_samp =  decode_hex(hex_str[12:14], fill_value = fill_value)
                    if isFillValue(n_samp, fill_value) or n_samp == 0:
                        data |= {
                            "PRES": fill_value,
                            "TEMP": fill_value,
                            "PSAL": fill_value,
                            "n_samp": n_samp
                        }
                    else:
                        data |= {
                            "PRES": decode_hex(
                                hex_str[:4], cut = 0x8000, scalar = 0.1, dp = 1, 
                                fill_value = fill_value
                            ),
                            "TEMP": decode_hex(
                                hex_str[4:8], cut = 0xf000, scalar = 0.001, dp = 3, 
                                fill_value = fill_value
                            ),
                            "PSAL": decode_hex(
                                hex_str[8:12], cut = 0xf000, scalar = 0.001, dp = 3,
                                fill_value = fill_value
                            ),
                            "n_samp" : n_samp
                        }

                    n_samp = decode_hex(hex_str[26:28], fill_value = fill_value)
                    if isFillValue(n_samp, fill_value) or n_samp == 0:
                        data |= {
                            "Phase": fill_value,
                            "TEMP_DOXY": fill_value,
                            "n_DOXY": n_samp
                        }
                    else:
                        data |= {
                            "Phase": decode_hex(
                                hex_str[14:20], 
                                cut = 0x1000000, scalar = 1e-5, offset = -10, dp = 5,
                                fill_value = fill_value
                            ),
                            "TEMP_DOXY": decode_hex(
                                hex_str[20:26],
                                cut = 0x1000000, scalar = 1e-6, offset = -1, dp = 6,
                                fill_value = fill_value
                            ),
                            "n_DOXY": n_samp
                        }

                    n_samp = decode_hex(hex_str[46:48], fill_value = fill_value)
                    if isFillValue(n_samp, fill_value) or n_samp == 0:
                        data |= {
                            "FLUORESCENCE_CHLA": fill_value,
                            "BETA_BACKSCATTERING700": fill_value,
                            "CDOM": fill_value,
                            "n_ECO": n_samp
                        }
                    else:
                        data |= {
                            "FLUORESCENCE_CHLA": decode_hex(
                                hex_str[28:34], cut=0x1000000, offset=-500,
                                fill_value = fill_value
                            ),
                            "BETA_BACKSCATTERING700": decode_hex(
                                hex_str[34:40], cut=0x1000000, offset=-500,
                                fill_value = fill_value
                            ),
                            "CDOM": decode_hex(
                                hex_str[40:46], cut=0x1000000, offset=-500,
                                fill_value = fill_value
                            ),
                            "n_ECO" : n_samp
                        }

                    n_samp = decode_hex(hex_str[72:74], fill_value = fill_value)
                    if isFillValue(n_samp, fill_value) or n_samp == 0:
                        data |= {
                            "OCR0": fill_value,
                            "OCR1": fill_value,
                            "OCR2": fill_value,
                            "OCR3": fill_value,
                            "n_OCR": n_samp
                        }
                    else:
                        data |= {
                            "OCR0": decode_hex(hex_str[48:54], cut=0x1000000),
                            "OCR1": decode_hex(hex_str[54:60], cut=0x1000000),
                            "OCR2": decode_hex(hex_str[60:66], cut=0x1000000),
                            "OCR3": decode_hex(hex_str[66:72], cut=0x1000000),
                            "n_OCR": n_samp                            
                        }

                    data |= {
                        "tilt": decode_hex(hex_str[74:76], cut=0x100, scalar = 0.1),
                        "tilt_sd": decode_hex(hex_str[76:78], cut=0x100, scalar = 0.01)
                    }

                    if n == 86:

                        n_samp = decode_hex(hex_str[84:86], fill_value = fill_value)
                        if isFillValue(n_samp, fill_value) or n_samp == 0:
                            data["pH_V"] = fill_value
                            data["n_pH"] = n_samp
                        else:
                            data["pH_V"] = decode_hex(
                                hex_str[78:84],
                                cut=0x1000000, scalar=1e-6, offset=-2.5000005, dp=6,
                                fill_value = fill_value
                            )
                            data["n_pH"] = n_samp

                if rx_match[2] is None:
                    repeat = 1
                else:
                    repeat = int(rx_match[2])
                
                for _i in range(repeat):
                    sci_data.append(data.copy())

            elif (rx_match := cont_header_rx.match(line)):

                meta_dict["datetime"] = rx_match[1]
                meta_dict["instrument"] = rx_match[2]
                meta_dict["SerNo"] = rx_match[3]
                meta_dict["NSample"] = parseInt(rx_match[4], fill_value) 
                meta_dict["NBin"] = parseInt(rx_match[5], fill_value)

                if stage != 0:
                    logger(f'header at the wrong stage')
                
                stage = 1

            elif cp_ser_rx.match(line):

                if stage != 1:
                    logger(f'header at the wrong stage')
                    stage = 1

                for rx_match in cp_ser_rx.finditer(line):
                    meta_dict[rx_match[1]] = { "device": rx_match[2], "SerNo": rx_match[3] }
                line2 = line[rx_match.span()[1]:]
                for rx_match in cp_flag_rx.finditer(line2):
                    meta_dict[rx_match[1]] = rx_match[2]

            elif (rx_match := cp_tail_rx.match(line)):

                if stage == 2:
                    stage = 3

                if stage != 3:
                    logger(f"footer at the wrong stage")

                meta_dict["Resm"] = int(rx_match[1])
                meta_dict["Rstr"] = int(rx_match[2])
                meta_dict["Rbt"] = int(rx_match[3])

            elif line.strip() == "":
                pass

            elif line.strip() == "<EOT>":
                EOT_cnt += 1
                stage = 0
                out = {"data": sci_data, "meta": meta_dict}
                out_list.append(out)
                meta_dict = {}
                sci_data = []

            else:
                logger('Not decoded: "' + line + '"')

            line = next(lines_iter).rstrip()

    except StopIteration:
        if sci_data:
            logger('Science data found after the last "<EOT>"')
        if meta_dict:
            logger('Metadata found after the last "<EOT>"')
        if sci_data or meta_dict:
            out = {"data": sci_data, "meta": meta_dict}
            out_list.append(out)
            meta_dict = {}
            sci_data = []

    # EOT check
    if EOT_cnt == 0:
        logger('"<EOT>" missing')
    elif EOT_cnt > 1:
        logger('More than 1 "<EOT>" found')

    # pick the isus section to output
    num_out = len(out_list)
    if num_out == 1:
        out = out_list[0]
    elif num_out == 0:
        out = []
    else:
        # find the longest science record
        out_lens = [len(_x["data"]) for _x in out_list]
        max_len = 0
        max_idx = 0
        for (_i, _x) in enumerate(out_lens):
            if _x > max_len:
                max_idx = _i
                max_len = _x
        out = out_list[max_idx]

    if not sort:
        pass

    elif sort.lower().startswith("asc"):

        data_fill = []
        data_actual = []
        for _x in out["data"]:
            if isFillValue(_x["PRES"], fill_value):
                data_fill.append(_x)
            else:
                data_actual.append(_x)
        data_actual.sort(key=lambda x: -x["PRES"])
        out["data"] = data_actual + data_fill

    elif sort.lower().startswith("desc"):

        data_fill = []
        data_actual = []
        for _x in out["data"]:
            if isFillValue(_x["PRES"], fill_value):
                data_fill.append(_x)
            else:
                data_actual.append(_x)
        data_actual.sort(key=lambda x: x["PRES"])
        out["data"] = data_actual + data_fill

    return out


#### overall parser

def L0_parser(
    msg_dict, log_dict, dura_dict, isus_dict, cp_dict, 
    AOML_map, WMO_map, OCR_map, supp_dict, 
    consume=False, fill_value=None, fill_NaT=None, 
    logger=lambda x: print("[L0 parser] " + x)
):
    '''
    Parser for L0 json
    
    Warning: the input msg_dict and log_dict may be modified in-place. 
    Use defensive copy if needed
    '''

    config_dict = msg_dict.get("mission_config", {})
    engr_list = msg_dict.get("engineering_data", [{}])
    engr_dict = engr_list[-1]

    out_dict = {}

    # In general, prefer to extract info from engineering data as opposed to mission config
    # general header information
    t_string = datetime.now(UTC).replace(microsecond=0).isoformat()[:-6] + "Z"
    float_id = int(engr_dict["FloatId"])
    out_dict["FILE_CREATION_DATE"] = t_string
    out_dict["FILE_UPDATE_DATE"] = t_string
    out_dict["DECODER_VERSION"] = DECODER_VERSION
    out_dict["SCHEMA_VERSION"] = supp_dict["SCHEMA_VERSION"]
    out_dict["JSON_PROCESSING_LEVEL"] = JSON_PROCESSING_LEVEL
    out_dict["INTERNAL_ID_NUMBER"] = float_id
    out_dict["TRANSMISSION_ID_NUMBER"] = float_id
    out_dict["AOML_ID_NUMBER"] = AOML_map[float_id]
    out_dict["WMO_ID_NUMBER"] = WMO_map[float_id]

    instrument = infer_instrument(msg_dict)
    out_dict["INSTRUMENT_TYPE"] = instrument
    if instrument == "Unknown":
        logger("Unknown instrument type")

    out_dict["OPERATING_INSTITUTION"] = supp_dict["OPERATING_INSTITUTION"]
    out_dict["FILE_CREATION_INSTITUTION"] = supp_dict["FILE_CREATION_INSTITUTION"]
    out_dict["PI"] = supp_dict["PI"]
    out_dict["PROGRAM_NAME"] = supp_dict["PROGRAM_NAME"]
    out_dict["PROJECT_NAME"] = supp_dict["PROJECT_NAME"]
    out_dict["CYCLE_NUMBER"] = int(engr_dict["ProfileId"], 10)
    out_dict["POSITIONING_SYSTEM"] = infer_positioning(msg_dict)

    # interpreting mission config data

    # interpreting engineering data
    tmp = parse_engr_time(engr_dict, fill_NaT=fill_NaT)
    if tmp: 
        out_dict["Timestamps"] = tmp

    # interpreting GPS and Iridium location data
    if "gps" in msg_dict:
        out_dict["GPS"] = parse_gps(
            msg_dict["gps"], fill_value=fill_value, fill_NaT=fill_NaT
        )
        if consume: del msg_dict["gps"]
    if "Iridium" in msg_dict:
        out_dict["Iridium"] = parse_iridium(
            msg_dict["Iridium"], fill_value=fill_value, fill_NaT=fill_NaT
        )
        if consume: del msg_dict["Iridium"]

    # interpret log data
    if log_dict:
        log_out = log_extractor(log_dict, fill_value=fill_value)
    else:
        log_out = {}
    
    # Interpreting science data
    OCR_submap = None if (OCR_map is None) else OCR_map.get(float_id, None)
    if "discrete_samples" in msg_dict:
        discrete = parse_discrete(
            msg_dict["discrete_samples"], OCR_map = OCR_submap, 
            fill_value=fill_value, logger=logger
        )
        if consume: del msg_dict["discrete_samples"]
    else:
        discrete = {}

    if "hires_discrete_samples" in msg_dict:
        hires_discrete, hires_meta = parse_discrete_hires(
            msg_dict["hires_discrete_samples"],
            fill_value=fill_value, fill_NaT=fill_NaT, 
            logger=logger
        )
        if consume: del msg_dict["hires_discrete_samples"]
    else:
        hires_discrete = []
        hires_meta = {}


    if "cont_samples" in msg_dict:
        continuous, meta_continuous = decode_continuous(
            msg_dict["cont_samples"], sort="asc", 
            fill_value=fill_value, fill_NaT=fill_NaT,
            logger=logger
        )
        if consume: 
            del msg_dict["cont_samples"]

        if cp_dict is not None and cp_dict:
            logger("Binned data found in both .msg and .cp files")
            if len(continuous) < len(cp_dict["data"]):
                continuous = cp_dict["data"]
                meta_continuous = cp_dict["meta"]

    elif (cp_dict is not None) and cp_dict:
        continuous = cp_dict["data"]
        meta_continuous = cp_dict["meta"]

    else:
        continuous = []
        meta_continuous = {}


    if "ParkPt" in msg_dict:
        parked = msg_dict["ParkPt"]
        if "UNIX_time" in parked[0]:
            parked = parse_parked(
                parked, "NAVIS_ParkPt", 
                fill_value = fill_value, fill_NaT = fill_NaT,
                logger = logger
            )
        else:
            parked = parse_parked(
                parked, "ParkPt", 
                fill_value = fill_value, fill_NaT = fill_NaT,
                logger = logger
            )
        if consume: del msg_dict["ParkPt"]
    elif "ParkPts" in msg_dict:
        parked = parse_parked(
            msg_dict["ParkPts"], "ParkPts", 
            fill_value = fill_value, fill_NaT = fill_NaT,
            logger = logger
        )
        if consume: del msg_dict["ParkPts"]
    elif "ParkPtFlbb" in msg_dict:
        parked = parse_parked(
            msg_dict["ParkPtFlbb"], "ParkPtFlbb", 
            fill_value = fill_value, fill_NaT = fill_NaT,
            logger = logger
        )
        if consume: del msg_dict["ParkPtFlbb"]
    else:
        parked = {}

    # interpret calibration data
    if "AirCal" in msg_dict:
        air_cal = msg_dict["AirCal"]
        if "UNIX_time" in air_cal[0]:
            air_cal = parse_AirCal(
                air_cal, "NAVIS", OCR_map = OCR_submap,
                fill_value = fill_value, fill_NaT = fill_NaT
            )
        else:
            air_cal = parse_AirCal(
                air_cal, "APEX", OCR_map = OCR_submap,
                fill_value = fill_value, fill_NaT = fill_NaT
            )
        if consume: del msg_dict["AirCal"]
    else:
        air_cal = {}

    # write out timestamp of fall, drift, and rise of float
    if "Rise" in log_out: 
        out_dict["Fall"] = log_out["Fall"]
    if "Traj" in parked:
        out_dict["Drift"] = parked["Traj"]
    if "Fall" in log_out:
        out_dict["Rise"] = log_out["Rise"]

    # write out piston adjustments
    if "Piston" in log_out:
        out_dict["Piston"] = log_out["Piston"]

    if "profile_terminated" in msg_dict:
        out_dict["profile_terminated"] = decode_time(
            msg_dict["profile_terminated"]["time"], fill_NaT
        )

    if "meta" in discrete:
        out_dict["metadata_Discrete"] = discrete["meta"]
    if hires_meta:
        out_dict["metadata_Discrete_HiRes"] = hires_meta
    if meta_continuous:
        out_dict["metadata_Binned"] = meta_continuous

    # Write out CTD data
    if "CTD" in discrete:
        out_dict["CTD_Discrete"] = discrete["CTD"]
    if hires_discrete:
        out_dict["CTD_Discrete_HiRes"] = hires_discrete
    if continuous:
        out_dict["CTD_Binned"] = continuous
    if "CTD" in parked:
        out_dict["CTD_Drift"] = parked["CTD"]

    # Write out extra sensor data
    if "FLBB" in discrete:
        out_dict["ECO_Discrete"] = discrete["FLBB"]
    if "FLBB" in parked:
        out_dict["ECO_Drift"] = parked["FLBB"]
    if "FLBB" in air_cal:
        out_dict["ECO_Surface"] = air_cal["FLBB"]

    if "Optode" in discrete:
        out_dict["DO_Discrete"] = discrete["Optode"]
    if "Optode" in air_cal:
        out_dict["DO_Surface"] = air_cal["Optode"]

    if "pH" in discrete:
        out_dict["pH_Discrete"] = discrete["pH"]

    if "OCR" in discrete:
        out_dict["OCR_Discrete"] = discrete["OCR"]
    if "OCR" in air_cal:
        out_dict["OCR_Surface"] = air_cal["OCR"]

    if "NO3" in discrete:
        out_dict["NITRATE_Discrete"] = discrete["NO3"]

    # Write raw mission config and engineering data
    if config_dict:
        out_dict["Mission"] = parse_mission_config(config_dict)
        if consume: del msg_dict["mission_config"]
    if any(engr_list):
        out_dict["Engineering_Data"] = parse_engineering_data(engr_list)
        if consume: del msg_dict["engineering_data"]

    # Write log data
    if log_dict is not None:
        out_dict["Log"] = log_dict.copy()
        if consume: log_dict.clear()

    # Write dura data
    if dura_dict is not None:
        out_dict["dura"] = dura_dict.copy()
        if consume: dura_dict.clear()

    # Write isus data
    if isus_dict is not None:
        out_dict["isus"] = isus_dict.copy()
        if consume: isus_dict.clear()

    return out_dict

    
#### script use utilities

def make_outfile_stem(name, AOML_map, nest=False, cycle=None, level=0):

    if isinstance(name, str):

        if "." in name:

            if cycle is None:
                name, cycle = name.split(".")
            else:
                name, _ = name.split(".")

        name = int(name)

    if isinstance(cycle, str):
        cycle = int(cycle)

    aoml = AOML_map[name]

    if nest:
        return f"{aoml:05}/{aoml:05}_{name:06}_L{level:01}_{cycle:04}"
    else:
        return f"{aoml:05}_{name:06}_L{level:01}_{cycle:04}"


#### Script mode

if __name__=="__main__":

    import argparse, pathlib, os, pickle, json
    import jsonschema

    default_map = "L0_maps.pkl"
    default_aoml = "AomlIdMap"
    default_wmo = "WmoIdMap"
    default_ocr = "OcrMap.csv"
    default_supp = "json_supp.json"
    dura_type = None

    def is_latter_newer(path1, path2):
        t1 = pathlib.Path(path1).stat().st_mtime
        t2 = pathlib.Path(path2).stat().st_mtime
        return t2 > t1


    def is_timestamp_newer(tstamp, path):
        t2 = pathlib.Path(path).stat().st_mtime
        if isinstance(tstamp, datetime):
            tstamp = tstamp.timestamp()
        return tstamp > t2


    def iter_subdirectories(root):

        root = pathlib.Path(root)

        for p in root.rglob("*"):
            if p.is_dir():
                yield p


    def derive_filenames(path):

        path = pathlib.Path(path)
        
        suffix = path.suffix
        if suffix and suffix[1:].isalpha():
            path = path.with_suffix("")

        log = path.with_name(path.name + ".log")
        cp = path.with_name(path.name + ".cp")
        dura = path.with_name(path.name + ".dura")
        isus = path.with_name(path.name + ".isus")

        return (log, cp, dura, isus)


    def generate_json(
        msg_path, aux, out_root=".", 
        nest=False, update=False,
        validator=None, logger=print
    ):

        AOML_map = aux["aoml"]
        WMO_map = aux["wmo"]
        OCR_map = aux["ocr"]
        supp_dict = aux["supp"]

        msg = pathlib.Path(msg_path)
        stem = msg.with_suffix("")

        logger(f"Processing {stem}...")

        out_name = make_outfile_stem(stem.name, AOML_map, nest=nest)
        out_path = pathlib.Path(out_root).joinpath(out_name + ".json")

        log, cp, dura, isus = derive_filenames(msg_path)

        out_flag = out_path.is_file()
        log_flag = log.is_file()
        cp_flag = cp.is_file()
        dura_flag = dura.is_file()
        isus_flag = isus.is_file()

        out_t = out_path.stat().st_mtime if out_flag else 0
        msg_t = msg.stat().st_mtime
        log_t = log.stat().st_mtime if log_flag else 0
        cp_t = cp.stat().st_mtime if cp_flag else 0
        dura_t = dura.stat().st_mtime if dura_flag else 0
        isus_t = isus.stat().st_mtime if isus_flag else 0

        if update and out_t > max(msg_t, log_t, cp_t, dura_t, isus_t):
            logger("Nothing to do. Bail.")
            return None

        msg_dict = msg_tokenizer(
            msg, logger=lambda x: logger("[MSG] " + x)
        )

        if log_flag:
           log_list = log_tokenizer(
                log, fill_value=-999,
                logger=lambda x: logger("[LOG] " + x)
            )

        else:
            log_list = None

        if cp_flag:
            cp_dict = None
        else:
            cp_dict = None

        if dura_flag:
            dura_dict = dura_tokenizer(
                dura, dura_type,
                fill_value=-999,
                logger=lambda x: logger("[DURA] " + x)
            )
        else:
            dura_dict = None

        if isus_flag:
            isus_dict = isus_tokenizer(
                isus,
                fill_value=-999,
                logger=lambda x: logger("[ISUS] " + x)
            )
        else:
            isus_dict = None

        out = L0_parser(
            msg_dict, log_list, dura_dict, isus_dict, cp_dict,
            AOML_map, WMO_map, OCR_map, supp_dict,
            consume=False, fill_value=-999, fill_NaT=None, 
            logger=lambda x: print("[L0 parser] " + x)
        )

        if validator is not None:
            try:
                jsonschema.validate(out, validator)
            except jsonschema.exceptions.ValidationError as e:
                logger(f"Schema validation failed: {e.message}. Bail.")
                return None

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w") as outfile:
            logger(f"Writing output to {out_path}")
            json.dump(out, outfile, indent=2)

        return None


    def write_mapping(aoml, wmo, ocr, supp, out, update=False, logger=print):

        aoml_p = pathlib.Path(aoml)
        wmo_p = pathlib.Path(wmo)
        ocr_p = pathlib.Path(ocr)
        supp_p = pathlib.Path(supp)
        out_p = pathlib.Path(out)

        if update and pathlib.Path(out).is_file():

            aoml_t = aoml_p.stat().st_mtime if aoml_p.is_file() else 0
            wmo_t = wmo_p.stat().st_mtime if wmo_p.is_file() else 0
            ocr_t = ocr_p.stat().st_mtime if ocr_p.is_file() else 0
            supp_t = supp_p.stat().st_mtime if supp_p.is_file() else 0
            out_t = out_p.stat().st_mtime

            if (out_t > ocr_t) and (out_t > aoml_t) and (out_t > wmo_t) and (out_t > supp_t):
                logger("Nothing to do. Exit.")
                return # nothing to do

            if out_p.suffix == ".json":
                with open(out, "r") as infile:
                    data = json.load(infile)
            else:
                with open(out, "rb") as infile:
                    data = pickle.load(infile)

            if (out_t < ocr_t):
                logger("Parsing OCR file...")
                data["ocr"] = parse_OCR_map(ocr_p)
            if (out_t < aoml_t):
                logger("Parsing AOML ID file...")
                data["aoml"] = parse_AOML_ID_map(aoml_p, logger=logger)
            if (out_t < wmo_t):
                logger("Parsing WMO ID file...")
                data["wmo"] = parse_WMO_ID_map(wmo_p, logger=logger)
            if (out_t < supp_t):
                logger("Parsing supplemental info file...")
                with open(supp_p, "r") as infile:
                    data["supp"] = json.load(infile)

        else:
            data = {}
            
            logger("Parsing OCR file...")
            data["ocr"] = parse_OCR_map(ocr_p)

            logger("Parsing AOML ID file...")
            data["aoml"] = parse_AOML_ID_map(aoml_p, logger=logger)

            logger("Parsing WMO ID file...")
            data["wmo"] = parse_WMO_ID_map(wmo_p, logger=logger)

            logger("Parsing supplemental info file...")
            with open(supp_p, "r") as infile:
                data["supp"] = json.load(infile)

        if out_p.suffix == ".json":
            logger(f"Writing output to {out_p}")
            with open(out_p, "w") as outfile:
                json.dump(data, outfile, indent=2)
        else:
            logger(f"Writing output to {out_p}")
            with open(out_p, "wb") as outfile:
                pickle.dump(data, outfile)


    # create parser; delegate to sub-parsers
    parser = argparse.ArgumentParser(description='''
        UW json decoder, Level 0, version {}.
        Combine .msg, .log, .dura, .isus and .cp files into a single .json file.
    '''.format(DECODER_VERSION))
    subparsers = parser.add_subparsers(dest="command")

    # build-aux command
    p_build = subparsers.add_parser(
        "build",
        help="Build the required auxiliary data for conversion",
    )
    p_build.add_argument(
        "-u", "--update", action="store_true",
        help="update mode: update packed file only if raw data is newer"
    )
    p_build.add_argument(
        "--aoml", default=default_aoml,
        help="path of the internal float ID to AOML ID mapping file"
    )
    p_build.add_argument(
        "--wmo", default=default_wmo,
        help="path of the internal float ID to WMO ID mapping file"
    )
    p_build.add_argument(
        "--ocr", default=default_ocr,
        help="path of the OCR channel identification file"
    )
    p_build.add_argument(
        "--supp", default=default_supp,
        help="path of the supplemental json information file"
    )
    p_build.add_argument(
        "-d", "--in_dir", default=".",
        help="common root path of the input files. Default to '.'"
    )
    p_build.add_argument(
        "-o", "--output", default=default_map,
        help="output file name. Can be .json or .pkl (pickle)"
    )

    # convert command
    p_conv = subparsers.add_parser(
        "convert",
        help="Convert plain text data files into a single parsed .json file"
    )
    p_conv.add_argument(
        "-p", "--pass_over", action="store_true",
        help="if true, files that produced error is passed over (as opposed to halt)"
    )
    p_conv.add_argument(
        "-u", "--update", action="store_true",
        help="update mode: update output only on newer input(s)"
    )
    p_conv.add_argument(
        "-r", "--recursive", action="store_true",
        help="whether to descend into subfolders of IN_DIR"
    )
    p_conv.add_argument(
        "-n", "--nest_output", action="store_true",
        help="whether output should be organized by folders of float ID"
    )
    p_conv.add_argument(
        "-m", "--mapping", default=default_map, metavar="MAP",
        help="location of the auxillary data file, default to 'L0_maps.pkl'"
    )
    p_conv.add_argument(
        "-s", "--schema", default=None,
        help="path of json schema for validation (omit to skip validation)"
    )
    p_conv.add_argument(
        "-i", "--input", default="*.*",
        help="input profiles (no file extension). Can be glob pattern. Default to '*.*'"
    )
    p_conv.add_argument(
        "-d", "--in_dir", default=".",
        help="input directory, default='.'"
    )
    p_conv.add_argument(
        "-o", "--out_dir", default=".", metavar="OUT",
        help="output directory, default to '.'"
    )

    # validate command
    p_valid = subparsers.add_parser(
        "validate",
        help="Validate the .json file against a provided schema"
    )
    p_valid.add_argument(
        "-r", "--recursive", action="store_true",
        help="whether to descend into subfolders of IN_DIR"
    )
    p_valid.add_argument(
        "-s", "--schema", default="UW_schema_L0.json",
        help="path of json schema for validation"
    )
    p_valid.add_argument(
        "-i", "--input", default="*.json",
        help="input .json files. Can be glob pattern. Default to '*.json'"
    )
    p_valid.add_argument(
        "-d", "--in_dir", default=".",
        help="input directory, default to '.'"
    )

    # parse input arguments
    args = parser.parse_args()

    # build auxiliary data file
    if args.command == "build":

        root = pathlib.Path(args.in_dir)

        aoml = root.joinpath(args.aoml)
        wmo = root.joinpath(args.wmo)
        ocr = root.joinpath(args.ocr)
        supp = root.joinpath(args.supp)
        out = pathlib.Path(args.output)

        write_mapping(aoml, wmo, ocr, supp, out, update=args.update)

    # perform conversion to json
    elif args.command == "convert":

        # load auxiliary map
        map_path = pathlib.Path(args.mapping)
        if map_path.suffix == ".json":
            with open(map_path, "r") as infile:
                aux = json.load(infile)
        else:
            with open(map_path, "rb") as infile:
                aux = pickle.load(infile)

        if args.schema is not None:
            with open(args.schema, "r") as infile:
                validator = json.load(infile)
        else:
            validator = None

        in_glob = args.input + ".msg"

        root = pathlib.Path(args.in_dir)

        if args.recursive:
            targets = []
            for _p in iter_subdirectories(root):
                targets = itertools.chain(targets, _p.glob(in_glob))
        else:
            targets = root.glob(in_glob)

        for _x in targets:
            if args.pass_over:
                try:
                    generate_json(
                        _x, aux,
                        out_root=args.out_dir,
                        nest=args.nest_output,
                        update=args.update,
                        validator=validator
                    )
                except Exception as e:
                    print(f"[MAIN] Unknown error while processing {_x}. File skipped")
                    print(f"Error: {e}")
            else:
                generate_json(
                    _x, aux,
                    out_root=args.out_dir,
                    nest=args.nest_output,
                    update=args.update,
                    validator=validator
                )

    # validate output json
    elif args.command == "validate":

        with open(args.schema, "r") as infile:
            validator = json.load(infile)

        root = pathlib.Path(args.in_dir)

        if args.recursive:
            targets = []
            for _p in iter_subdirectories(root):
                targets = itertools.chain(targets, _p.glob(args.input))
        else:
            targets = root.glob(args.input)

        for _x in targets:

            print(f"Validating {_x}...")

            with open(_x, "r") as infile:
                _j = json.load(infile)

            try:
                jsonschema.validate(_j, validator)
            except jsonschema.exceptions.ValidationError as e:
                print(f"[WARNING] Validation failed: {e.message}.")
            else:
                print("Validation succeeded.")
