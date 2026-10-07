MOJIBAKE_MARKERS = ("脛", "脧", "禄", "搂", "驴", "篓", "脮", "脣", "脪", "脙")


def repair_mojibake_filename(value: str) -> str:
    """Repair filenames that went through UTF-8 -> GBK -> Latin-1 corruption."""
    if sum(value.count(marker) for marker in MOJIBAKE_MARKERS) < 2:
        return value
    try:
        intermediate = value.encode("gbk").decode("utf-8")
        repaired = intermediate.encode("latin1").decode("gbk")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return value
    original_noise = sum(value.count(marker) for marker in MOJIBAKE_MARKERS)
    repaired_noise = sum(repaired.count(marker) for marker in MOJIBAKE_MARKERS)
    return repaired if repaired_noise < original_noise else value
