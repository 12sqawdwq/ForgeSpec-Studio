"""Selected hoisting series. Join only on the designation or dimension interval printed on both pages."""


def specs(ocr_rows, flag):
    def table(caption, standard):
        return [row for _, row in ocr_rows(caption, standard)]

    def hook(_pdf, _spec):
        shanks = {r["hook_no"]: r for r in table("9-1-113", "GB/T 10051.5—2010")}
        rows, issues = [], []
        for r in table("9-1-104", "GB/T 10051.1—2010"):
            s = shanks[r["hook_no"]]
            row = dict(
                s,
                **{k: v for k, v in r.items() if k != "hook_no"},
                designation=" ".join(r[k] for k in ("hook_no", "strength", "duty")),
            )
            ok = (
                s["m"] + s["n"] < s["l2"] < s["l4"]
                and s["d4"] < int(s["thread"][1:]) <= s["d1"]
                and (not rows or r["capacity_t"] < rows[-1]["capacity_t"])
            )
            rows.append(flag(row, ok, issues, "same hook number; shank datums ordered and capacity falls with duty"))
        return rows, issues

    def sheave(_pdf, _spec):
        standard = "GB/T 27546—2011"
        [selection] = table("9-1-88", standard)
        [groove] = table("9-1-89", standard)
        issues = []
        ok = (
            all(selection[k] == groove[k] for k in ("rope_gt", "rope_le"))
            and groove["B_cast"] > groove["W"] > 2 * groove["r"] > groove["rope_le"]
            and groove["H"] > groove["r"]
        )
        rows = [
            flag(
                dict(groove, designation=str(d), D=d),
                ok and d > groove["H"] * 2,
                issues,
                "matching rope interval and cast rim around groove",
            )
            for d in selection["diameters"]
        ]
        return rows, issues

    def drum(_pdf, _spec):
        standard = "JB/T 9006—2014"
        ds = [d for r in table("9-1-81", standard) for d in r["diameters"]]
        [groove] = table("9-1-82", standard)
        issues = []
        ok = (
            groove["P1"] > groove["rope_le"]
            and 0.53 * groove["rope_le"] <= groove["r"] <= 0.6 * groove["rope_le"]
            and groove["H1_min"] < groove["r"]
        )
        rows = [
            flag(
                dict(groove, designation=str(d), D=d),
                ok and (i == 0 or d > ds[i - 1]),
                issues,
                "ascending D and standard groove at upper rope endpoint",
            )
            for i, d in enumerate(ds)
        ]
        return rows, issues

    def idler(_pdf, _spec):
        standard = "GB/T 10595—2009"
        [roller] = table("9-2-10", standard)
        [trough] = table("9-2-11", standard)
        row = dict(trough, **{k: roller[k] for k in ("d1", "b", "n", "m")})
        ok = (
            trough["B"] == roller["B"]
            and trough["D"] in roller["diameters"]
            and trough["L"] in roller["lengths"]
            and trough["H2"] > trough["H"] > trough["H1"]
            and row["b"] < row["d1"] < row["D"]
        )
        issues = []
        return [
            flag(
                row, ok, issues, "same B, D and L in independent roller and assembly tables; flats narrower than shaft"
            )
        ], issues

    def spec(id, year, cites, pages, tables, family, zh, en, columns, extract):
        return dict(
            id=id,
            year=year,
            cites=cites,
            pages=pages,
            table=tables,
            family=family,
            vol=2,
            iso=None,
            key="designation",
            from_ocr=True,
            title=en,
            title_zh=zh,
            description_en=en,
            description_zh=zh,
            columns={k: label for k, label in columns},
            extract=extract,
        )

    return [
        spec(
            "Single hook 1.6",
            2010,
            "GB/T 10051.1 and GB/T 10051.5",
            [1484, 1489],
            "9-1-104, 9-1-113",
            "crane_hook",
            "1.6号M级直柄单钩各工作级别额定起重量与柄端尺寸",
            "No. 1.6 class M straight hook: duty ratings and shank dimensions",
            [
                ("designation", "hook number, strength and duty"),
                ("hook_no", "hook number"),
                ("strength", "strength class"),
                ("duty", "mechanism duty"),
                ("capacity_t", "tabulated load, tonnes"),
                ("thread", "shank thread"),
                *((k, "mm") for k in ("d1", "d2", "d4", "e3", "f4", "l2", "l4", "m", "n")),
            ],
            hook,
        ),
        spec(
            "Cast sheave 12",
            2011,
            "GB/T 27546",
            [1466, 1468],
            "9-1-88, 9-1-89",
            "pulley_block",
            "钢丝绳直径大于11至12毫米铸造滑轮匹配与绳槽",
            "Common cast sheave matches for rope over 11 through 12 mm",
            [
                ("designation", "D, mm"),
                ("D", "groove bottom diameter, mm"),
                ("rope_gt", "exclusive, mm"),
                ("rope_le", "inclusive, mm"),
                ("r", "root radius, mm"),
                ("H", "groove depth, mm"),
                ("W", "groove mouth, mm"),
                ("B_cast", "cast rim width, mm"),
            ],
            sheave,
        ),
        spec(
            "Drum series 14",
            2014,
            "JB/T 9006",
            [1456, 1457],
            "9-1-81, 9-1-82",
            "rope_drum",
            "卷筒直径系列与大于13至14毫米钢丝绳的标准槽形",
            "Preferred drum diameters and standard grooves for rope over 13 through 14 mm",
            [
                ("designation", "D, mm"),
                ("D", "root diameter, mm"),
                ("rope_gt", "exclusive, mm"),
                ("rope_le", "inclusive, mm"),
                ("r", "root radius, mm"),
                ("P1", "pitch, mm"),
                ("H1_min", "minimum depth, mm"),
                ("r1_min", "minimum crest radius, mm"),
            ],
            drum,
        ),
        spec(
            "Trough idler G404",
            2009,
            "GB/T 10595",
            [1530, 1531],
            "9-2-10, 9-2-11",
            "trough_idler",
            "800毫米带宽、108毫米辊径的35度三辊组",
            "35-degree three-roller set for an 800 mm belt, 108 mm body diameter",
            [
                ("designation", "roller code"),
                ("drawing", "assembly drawing number"),
                ("angle_deg", "trough angle"),
                *((k, "mm") for k in ("B", "D", "L", "C", "H", "H1", "H2", "d1", "b", "n", "m")),
            ],
            idler,
        ),
    ]
