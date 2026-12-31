"""申万官方历史表与分类表。仅本客户端补入站点漏发的中间证书。"""

import io
import ssl

import httpx
import pandas as pd

BASE = "https://www.swsresearch.com/swindex/pdf/SwClass2021/"
# https://cacerts.digicert.com/GeoTrustG2TLSCNRSA4096SHA2562022CA1.crt
INTERMEDIATE = """
-----BEGIN CERTIFICATE-----
MIIFxjCCBK6gAwIBAgIQDwa7CTBhSCZ/yhtxwduAfTANBgkqhkiG9w0BAQsFADBh
MQswCQYDVQQGEwJVUzEVMBMGA1UEChMMRGlnaUNlcnQgSW5jMRkwFwYDVQQLExB3
d3cuZGlnaWNlcnQuY29tMSAwHgYDVQQDExdEaWdpQ2VydCBHbG9iYWwgUm9vdCBH
MjAeFw0yMjEyMTUwMDAwMDBaFw0zMjEyMTQyMzU5NTlaMFsxCzAJBgNVBAYTAlVT
MRcwFQYDVQQKEw5EaWdpQ2VydCwgSW5jLjEzMDEGA1UEAxMqR2VvVHJ1c3QgRzIg
VExTIENOIFJTQTQwOTYgU0hBMjU2IDIwMjIgQ0ExMIICIjANBgkqhkiG9w0BAQEF
AAOCAg8AMIICCgKCAgEAn1dxOo4OzYa4O1EJd0nhFI5QB/kXAJTHRI6C1J2Gz86B
Ge9+DD8R4vexG7/QnUvV+5887o+G4enlkDwJV1Pehq4i0n+X6VKIPg5cThCx6/o0
3bUkLWld7slhi3Hli/MaosZZuytdU1uCzQlGpaLB2TiTZbDImiVaykdfwl8V6AXP
0Ab4wIcvPggl4qlwyPsBY6NODbP884BmL1ntdXfzecGst30FnAtm4w+PTo0I1T3F
ITYXaNuIJnKonD1xXaN4Ar/rvcpKpntxVyZQ2T1Lb7vlfYISqNF+1ugpTzKnI1z7
xV7tSqXd2vs6Csy6yFN+QLWwMnGWuQkvrO1m+F7V85S9ECpbqn9qNtKl8gIQ7JeZ
BmBdLroW+4j1PDzBWmSWKB+gvRubVSTuoDR3VCtlI4G/Uh+ObF4UStbhKjr1SNCW
JcrB1oF+wWBl8Bvozm4xflyyGDY47KCP/Fn9X5GHDNLQA9R0zqDKRumipp1UXswF
uzH0I+gOuqSdZSsYID9XSVq6adcJ3rIMAcTuODcrPrJssOFKGFUbmY/VxbxMgYHI
/07Zfdxoa+q0osWpofbMhLPZz9UuJFBCLsjgSckkSU02/4itmLm9e3lt6E/4q9Mc
MCaS8+qrLWKG9wQtviC8zGynEXpxjEQE8WyrfeYKyXwZFCPB4rpTw1joJmGFeLUC
AwEAAaOCAX4wggF6MBIGA1UdEwEB/wQIMAYBAf8CAQAwHQYDVR0OBBYEFEFOjmmd
9G4l7HgUHH7XzR2Zz/lrMB8GA1UdIwQYMBaAFE4iVCAYlebjbuYP+vq5Eu0GF485
MA4GA1UdDwEB/wQEAwIBhjAdBgNVHSUEFjAUBggrBgEFBQcDAQYIKwYBBQUHAwIw
dAYIKwYBBQUHAQEEaDBmMCMGCCsGAQUFBzABhhdodHRwOi8vb2NzcC5kaWdpY2Vy
dC5jbjA/BggrBgEFBQcwAoYzaHR0cDovL2NhY2VydHMuZGlnaWNlcnQuY24vRGln
aUNlcnRHbG9iYWxSb290RzIuY3J0MEAGA1UdHwQ5MDcwNaAzoDGGL2h0dHA6Ly9j
cmwuZGlnaWNlcnQuY24vRGlnaUNlcnRHbG9iYWxSb290RzIuY3JsMD0GA1UdIAQ2
MDQwCwYJYIZIAYb9bAIBMAcGBWeBDAEBMAgGBmeBDAECATAIBgZngQwBAgIwCAYG
Z4EMAQIDMA0GCSqGSIb3DQEBCwUAA4IBAQAkpDVI+nCKnAEEpDfldytHXUYOr2ys
aGeboE3d1KAN4Gt+eioRvgNdmDKbVFCYY0C6ErIXIvSGXafsprU2dclka/kmH+9U
4q3v5Acx6KwcnEuYLN0QOtrlQ9s3Z4IbIzdYUv8IauXC27a3x99x2WMVxNu1KGJy
0r1Z+Xya1adf9/e1LFj1CGdq9HfQ/HFWP2khzxQZ4u62sOHuZdPgtNidFOhQLC+2
5cNsPgqsaCrGLbSjzni7VN7NhAbTsLhA1oz41vHHB+q4ZzNlC01elmPBOtupe2HM
/lqMA/J/nTxc718THdxpszFllAET1/lFEolnqihpUFPaPjRwU7yZIseS
-----END CERTIFICATE-----
"""
# 分类前两位 -> 平台既有一级指数代码。二三级使用分类码，不是指数代码。
INDEX = {
    "11": "801010",
    "22": "801030",
    "23": "801040",
    "24": "801050",
    "27": "801080",
    "28": "801880",
    "33": "801110",
    "34": "801120",
    "35": "801130",
    "36": "801140",
    "37": "801150",
    "41": "801160",
    "42": "801170",
    "43": "801180",
    "45": "801200",
    "46": "801210",
    "48": "801780",
    "49": "801790",
    "51": "801230",
    "61": "801710",
    "62": "801720",
    "63": "801730",
    "64": "801890",
    "65": "801740",
    "71": "801750",
    "72": "801760",
    "73": "801770",
    "74": "801950",
    "75": "801960",
    "76": "801970",
    "77": "801980",
}
LEGACY = {
    "21": ("801020", "采掘"),
    "44": ("801190", "金融服务"),
    "25": ("801060", "建筑建材"),
    "26": ("801070", "机械设备"),
    "31": ("801090", "交运设备"),
    "32": ("801100", "信息设备"),
    "47": ("801220", "信息服务"),
}


def parse(history, catalog):
    names = pd.read_excel(io.BytesIO(catalog), dtype=str).fillna("")
    mapping = {
        code: (first, second, third)
        for code, first, second, third in names[
            ["行业代码", "一级行业名称", "二级行业名称", "三级行业名称"]
        ].itertuples(index=False, name=None)
    }
    data = pd.read_excel(io.BytesIO(history), dtype=str)
    result = []
    seen = set()
    carry = {}
    for symbol, stamp, code in data[["股票代码", "计入日期", "行业代码"]].itertuples(
        index=False, name=None
    ):
        symbol = symbol.zfill(6)
        day = pd.Timestamp(stamp).date().isoformat()
        if (
            not (symbol.isdigit() and code.isdigit() and len(symbol) == len(code) == 6)
            or (symbol, day) in seen
        ):
            raise ValueError("申万变更记录重复或代码错误")
        seen.add((symbol, day))
        prefix = code[:2]
        if prefix in LEGACY:
            index, first = LEGACY[prefix]
        else:
            index = INDEX[prefix]
            first = mapping[prefix + "0000"][0]
        _, second, third = mapping.get(code, ("", "", ""))
        if day < "2021-07-30":
            if symbol not in carry or carry[symbol][0] < day:
                carry[symbol] = (day, code)
            second = third = ""
            first = {
                "22": "化工",
                "35": "纺织服装",
                "45": "商业贸易",
                "46": "休闲服务",
                "63": "电气设备",
            }.get(prefix, first)
        result.append(
            dict(
                symbol=symbol,
                effective_date=day,
                industry_code=index,
                industry_name=first,
                industry_l2_code=code[:4] + "00",
                industry_l2_name=second,
                industry_l3_code=code,
                industry_l3_name=third,
                level=3,
                classification="sw",
                name_transition=False,
            )
        )
    # 跨版本仍有效的分类码在新版发布后才采用新版名称。
    for symbol, (_, code) in carry.items():
        if (symbol, "2021-07-30") in seen or code not in mapping:
            continue
        first, second, third = mapping[code]
        if third:
            result.append(
                dict(
                    symbol=symbol,
                    effective_date="2021-07-30",
                    industry_code=INDEX[code[:2]],
                    industry_name=first,
                    industry_l2_code=code[:4] + "00",
                    industry_l2_name=second,
                    industry_l3_code=code,
                    industry_l3_name=third,
                    level=3,
                    classification="sw",
                    name_transition=True,
                )
            )
    return result


def download(before_request):
    ctx = ssl.create_default_context()
    ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.load_verify_locations(cadata=INTERMEDIATE)
    with httpx.Client(
        verify=ctx,
        trust_env=False,
        timeout=35,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        },
    ) as client:

        def get(name):
            before_request()
            return client.get(BASE + name + ".xls").raise_for_status().content

        rows = parse(get("StockClassifyUse_stock"), get("SwClassCode_2021"))
        if len(rows) < 12000 or len({r["symbol"] for r in rows}) < 5500:
            raise ValueError("申万历史文件不完整")
        return rows
