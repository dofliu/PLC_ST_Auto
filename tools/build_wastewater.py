"""由「AI 草稿 + 工程師回答 + 人工整理」確定性重建 examples/cases/wastewater/(食品廠廢水處理;不經 LLM),流程與 build_geothermal.py 相同。

  python tools/build_wastewater.py           # 重新產生
  python tools/build_wastewater.py --check   # 只比對(不一致 exit 1;tests/test_cases.py 也會比對)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_geothermal as bg  # noqa: E402

CONFIG = {"DIR": os.path.join(bg.ROOT, "examples", "cases", "wastewater"), "NAME": "wastewater", "RACK_NAME": "食品廠廢水處理控制盤(匿名示範)",
          "PROGRAM": "WasteWater", "DATE": "2026-12-24",
          "FBS": {"EmergencyStopAndPanel": "fb_panel.st", "CollectionPumpStation": "fb_pumps.st", "NeutralizationAndDosing": "fb_dosing.st", "DischargeValveControl": "fb_discharge.st"}}


def main(argv=None):
    old = {k: getattr(bg, k) for k in CONFIG}
    try:
        for k, v in CONFIG.items():
            setattr(bg, k, v)
        return bg.main(argv)
    finally:
        for k, v in old.items():
            setattr(bg, k, v)


if __name__ == "__main__":
    raise SystemExit(main())
