"""从本地全量 DAY 和单日 COD 核对目录，输出新增、缺失和名称变更供复核。"""

from argparse import ArgumentParser
from pathlib import Path
from zipfile import ZipFile

from easy_quant.domain.market_data.indices import ETF_CATALOG, INDEX_CATALOG
from easy_quant.domain.market_data.tdx_catalog import EXTRA


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("daily", type=Path)
    args = parser.parse_args()
    with ZipFile(args.history) as archive:
        codes = {Path(n).stem.lower() for n in archive.namelist() if n.lower().endswith(".day")}
    names = {}
    cod_funds = set()
    with ZipFile(args.daily) as daily:
        for path in daily.namelist():
            if not path.lower().endswith(".cod"):
                continue
            market = Path(path).name[:2].lower()
            raw = daily.read(path)
            if len(raw) % 150:
                raise ValueError("COD 长度异常")
            for i in range(0, len(raw), 150):
                row = raw[i : i + 150]
                code = market + row[:6].decode("ascii").rstrip("\0 ")
                name = row[40:80].split(b"\0")[0].decode("gb18030", errors="replace").strip()
                names[code] = name
                if row[34] == 100 and "ETF" in name.upper() and not code.startswith("sz16"):
                    cod_funds.add(code)
                if row[34] == 1 and code not in INDEX_CATALOG:
                    print("待核指数", code, name)
    indices = {
        s
        for s in codes
        if s.startswith(("sh000", "sh88", "sh99", "sz39", "bj89")) and s != "sh888880"
    }
    funds = {
        s
        for s in codes
        if s.startswith(("sz158", "sz159", "sh51", "sh52", "sh53", "sh55", "sh56", "sh58"))
    }
    print("仅单日目录基金", len(cod_funds - funds))
    funds |= cod_funds
    catalog = {
        s if len(s) == 8 else ("sh" if s.startswith("5") else "sz") + s
        for s in INDEX_CATALOG | ETF_CATALOG
    }
    print("指数类", len(indices), "ETF", len(funds))
    for s in sorted((indices | funds) - catalog):
        print("待增", s, names.get(s, ""))
    for s in sorted(catalog - (indices | funds)):
        print("归档缺失", s)
    for s in sorted((indices | funds) & catalog):
        key = s if s in indices else s[2:]
        if key in EXTRA and names.get(s) and names[s] != EXTRA[key]:
            print("名称变化", s, EXTRA[key], names[s])


if __name__ == "__main__":
    main()
