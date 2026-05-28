#!/usr/bin/env python3
"""美林时钟数据更新脚本 — GitHub Actions 版"""
from __future__ import annotations

import json, math, sys
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd
import requests
from io import StringIO

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CN_TZ = timezone(timedelta(hours=8))


@dataclass
class IndicatorSpec:
    name: str
    bucket: str
    fred: str
    transform: str = "diff"
    higher_is_positive: bool = True
    weight: float = 1.0
    unit: str = ""

def fetch_fred(code: str, max_retries: int = 3) -> pd.DataFrame:
    for attempt in range(max_retries):
        try:
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}"
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
            df = pd.read_csv(StringIO(resp.text))
            df = df.rename(columns={"observation_date": "date", code: "value"})
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df["value"] = pd.to_numeric(df["value"].replace(".", pd.NA), errors="coerce")
            return df.dropna().sort_values("date")
        except Exception as e:
            if attempt == max_retries - 1:
                raise
    return pd.DataFrame()

def transform(df: pd.DataFrame, mode: str) -> pd.DataFrame:
    out = df.copy()
    if mode == "yoy":
        out["signal_value"] = out["value"].pct_change(12) * 100
    elif mode == "diff":
        out["signal_value"] = out["value"].diff()
    else:
        out["signal_value"] = out["value"]
    return out.dropna(subset=["signal_value"])

def calc_signal(values: pd.Series, higher_is_positive: bool = True) -> tuple[float, str]:
    values = pd.to_numeric(values, errors="coerce").dropna()
    if len(values) < 4:
        return 0.0, "flat"
    recent_n = min(3, max(1, len(values) // 3))
    prev_n = min(3, len(values) - recent_n)
    recent = values.iloc[-recent_n:].mean()
    prev = values.iloc[-recent_n - prev_n : -recent_n].mean()
    diff = float(recent - prev)
    scale = float(values.tail(min(36, len(values))).std(ddof=0))
    if not math.isfinite(scale) or scale == 0:
        scale = max(abs(float(values.tail(min(36, len(values))).mean())), 1.0)
    score = diff / scale
    if not higher_is_positive:
        score = -score
    score = max(-2.0, min(2.0, score))
    if score > 0.15:
        trend = "up"
    elif score < -0.15:
        trend = "down"
    else:
        trend = "flat"
    return score, trend

def quadrant(growth: float, inflation: float) -> dict:
    mapping = [
        (("recovery", "复苏"),  lambda g,i: g>=0 and i<0),
        (("overheat", "过热"),  lambda g,i: g>=0 and i>=0),
        (("stagflation", "滞胀"), lambda g,i: g<0 and i>=0),
        (("recession", "衰退"),  lambda g,i: g<0 and i<0),
    ]
    for (key, name), cond in mapping:
        if cond(growth, inflation):
            return {"key": key, "name": name}
    return {"key": "recession", "name": "衰退"}

def asset_view(qkey: str) -> list[dict]:
    mapping = {
        "recovery": [("股票","偏多","增长改善、通胀回落，风险偏好修复"),("债券","中性","降息预期有支撑，但风险资产吸引力更强"),("商品","中性","需求改善但通胀压力不强"),("黄金","中性","实际利率回落利好，风险偏好回升抵消"),("美元","偏空","宽松预期与风险偏好回升压制美元"),("现金","偏空","机会成本上升"),("BTC","友好","高弹性流动性资产，最受益于增长改善+利率压力下降")],
        "overheat": [("股票","中性","盈利支撑仍在，但利率/政策收紧风险上升"),("债券","偏空","通胀上行推升利率"),("商品","偏多","需求强、价格弹性高"),("黄金","中性","抗通胀属性与高利率压力并存"),("美元","中性","紧缩预期支撑，风险偏好压制"),("现金","中性","后半段防守价值上升"),("BTC","中性偏多","前半段可随风险资产上涨，后半段易受高利率压制")],
        "stagflation": [("股票","偏空","增长下行、成本压力上升"),("债券","中性偏空","增长弱利多，通胀高利空"),("商品","中性偏多","供给/通胀支撑，但需求走弱"),("黄金","偏多","避险与抗通胀属性增强"),("美元","偏多","避险与高利率支撑"),("现金","偏多","防御优先"),("BTC","承压","增长差+通胀高通常对应流动性紧")],
        "recession": [("股票","偏空","盈利下修、风险偏好弱"),("债券","偏多","通胀回落与宽松预期支撑"),("商品","偏空","需求收缩"),("黄金","中性偏多","避险/宽松预期支撑"),("美元","中性","避险支撑与宽松预期拉扯"),("现金","中性偏多","等待政策转向"),("BTC","中性","初期承压，后期若流动性转松可领先反弹")],
    }
    return [{"asset": a, "stance": s, "reason": r} for a, s, r in mapping[qkey]]

def build_country(code: str, name: str, specs: list) -> dict:
    indicators, errors = [], []
    scores = {"growth": [], "inflation": []}
    weights = {"growth": [], "inflation": []}
    for spec in specs:
        try:
            raw = fetch_fred(spec.fred)
            df = transform(raw, spec.transform)
            score, trend = calc_signal(df["signal_value"], spec.higher_is_positive)
            latest, prev = raw.iloc[-1], raw.iloc[-2]
            indicators.append({
                "name": spec.name, "bucket": spec.bucket,
                "latest": round(float(latest["value"]), 4),
                "previous": round(float(prev["value"]), 4),
                "unit": spec.unit, "date": latest["date"].strftime("%Y-%m-%d"),
                "trend": trend, "contribution": round(score, 3),
                "weight": spec.weight, "source": f"FRED:{spec.fred}",
            })
            scores[spec.bucket].append(score * spec.weight)
            weights[spec.bucket].append(spec.weight)
        except Exception as exc:
            errors.append({"indicator": spec.name, "source": f"FRED:{spec.fred}", "error": str(exc)})
    
    def avg(bucket: str) -> float:
        return float(sum(scores[bucket]) / sum(weights[bucket])) if weights[bucket] else 0.0
    
    growth_score = avg("growth")
    inflation_score = avg("inflation")
    q = quadrant(growth_score, inflation_score)
    confidence = "高" if len(indicators) >= max(6, int(len(specs)*0.75)) else ("中" if len(indicators) >= 4 else "低")
    
    now_str = datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S")
    return {
        "country": code, "countryName": name, "updatedAt": now_str,
        "model": "FRED公共数据；近3期趋势相对前3期，按标准差归一后加权",
        "growthScore": round(growth_score, 3),
        "inflationScore": round(inflation_score, 3),
        "quadrant": q, "confidence": confidence,
        "history": [{"date": now_str[:10], "growth": round(growth_score,3), "inflation": round(inflation_score,3), "quadrant": q["name"]}],
        "indicators": indicators, "assets": asset_view(q["key"]), "errors": errors,
    }

def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    us_specs = [
        IndicatorSpec("失业率","growth","UNRATE","diff",False,1.0,"%"),
        IndicatorSpec("非农就业","growth","PAYEMS","diff",True,1.0,"千人"),
        IndicatorSpec("工业生产指数","growth","INDPRO","diff",True,1.0,""),
        IndicatorSpec("零售销售","growth","RSAFS","diff",True,1.0,"百万$"),
        IndicatorSpec("实际PCE","growth","PCEC96","diff",True,1.0,"十亿$"),
        IndicatorSpec("CPI","inflation","CPIAUCSL","yoy",True,1.0,"指数"),
        IndicatorSpec("PCE物价指数","inflation","PCEPI","yoy",True,1.0,"指数"),
        IndicatorSpec("PPI","inflation","PPIACO","yoy",True,1.0,"指数"),
        IndicatorSpec("10Y通胀预期","inflation","T10YIE","diff",True,1.0,"%"),
    ]
    cn_specs = [
        IndicatorSpec("OECD中国领先指标","growth","CHNLOLITONOSTSAM","diff",True,1.0,""),
        IndicatorSpec("中国出口","growth","XTEXVA01CNM667S","diff",True,1.0,"美元"),
        IndicatorSpec("中国进口","growth","XTIMVA01CNM667S","diff",True,1.0,"美元"),
        IndicatorSpec("中国GDP现价","growth","MKTGDPCNA646NWDB","diff",True,0.5,"美元"),
        IndicatorSpec("中国CPI同比","inflation","CPALTT01CNM659N","diff",True,1.0,"%"),
        IndicatorSpec("中国CPI指数","inflation","CHNCPIALLMINMEI","yoy",True,1.0,"指数"),
    ]
    results = []
    for code, name, specs in [("us","美国",us_specs), ("cn","中国",cn_specs)]:
        data = build_country(code, name, specs)
        (DATA_DIR / f"{code}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        results.append(f"{code}: {data['quadrant']['name']} g={data['growthScore']} i={data['inflationScore']} ok={len(data['indicators'])} err={len(data['errors'])}")
        print(results[-1])
    return results

if __name__ == "__main__":
    main()
