def create_formats(workbook):
    return {
        "header": workbook.add_format({
            "bold": True,
            "border": 1,
            "align": "left",
            "bg_color": "#EBF3FB"

        }),
        "title": workbook.add_format({
            "bold": True,
            "font_size": 18,
            "align": "left"
        }),
        "number": workbook.add_format({"num_format": "#,##0"}),
        "currency": workbook.add_format({"num_format": "$#,##0"}),
        "percent": workbook.add_format({"num_format": "0.00%"}),
    }

def create_format_cache(workbook):
    cache = {}
    print("inside create_format_cache")
    def get_format(fmt_dict):
        print("Creating format 1:", fmt_dict)
        if not fmt_dict:
            return None

        key = tuple(sorted(fmt_dict.items()))

        if key in cache:
            return cache[key]

        format_props = {}

        if fmt_dict.get("bold"):
            format_props["bold"] = True

        if fmt_dict.get("is_red"):
            format_props["font_color"] = "red"

        if fmt_dict.get("is_green"):
            format_props["font_color"] = "green"

        print("Creating format 2:", format_props)  # 👈 DEBUG

        fmt = workbook.add_format(format_props)
        cache[key] = fmt
        return fmt

    return get_format
