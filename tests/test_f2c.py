"""F2c:合併 F2a 之後再審查發現的同類問題 —— 泵與風扇只能「繼續運轉到主汽閥關到位」,不能「自己啟動」。
F2a 的鎖存只涵蓋急停與泵要求停機;高壓 / 分離器跳脫的鎖定中,關到位極限開關一斷線,停著的泵就啟動(從來沒按過啟動也會)。"""
import json
import os
import random
import re
import unittest

from plc_st.interpreter import VirtualPLC
from plc_st.scenario import failures, run_scenario_full
from plc_st.workspace import harness, unit_test

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "geothermal")
SEAL = "\n    AND CoolingWaterPumpSetRunEnable AND NOT SteamValveClosed AND EStopOK AND NOT PlantShutdownRequest);"


def read(name):
    with open(os.path.join(DIR, name), encoding="utf-8") as f:
        return f.read()


def f2a_version(src):
    """F2a 的寫法:只有急停 / 泵要求停機會鎖存。"""
    for old, new in ((SEAL, " AND NOT SteamValveClosed AND NOT stopAllLatch);"),
                     ("\n\nCASE State OF\n  E_Plant#IDLE:", "\nIF NOT EStopOK OR PlantShutdownRequest THEN\n  stopAllLatch := TRUE;\nEND_IF;\n\nCASE State OF\n  E_Plant#IDLE:"),
                     ("AND SteamValveClosed THEN\n      valveFault := FALSE;\n", "AND SteamValveClosed THEN\n      valveFault := FALSE;\n      stopAllLatch := FALSE;\n"),
                     ("  tripNow : BOOL;\n", "  tripNow : BOOL;\n  stopAllLatch : BOOL;\n")):
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    return src


NORMAL = {"StartPB": False, "StopPB": True, "AlarmResetPB": False, "EStopOK": True, "HighPressureRelayOK": True, "SteamValveClosed": True, "SteamValveOpened": False}
UNIT = dict(NORMAL, SeparatorTrip=False, PlantShutdownRequest=False, PumpsPressurized=False)
PLANT = dict(NORMAL, Pump1OverloadOK=True, Pump2OverloadOK=True, Pump1PressureOK=False, Pump2PressureOK=False, TankPumpLevelOK=True, TankRefillLevelOK=True)
RATE = {"StartPB": .25, "AlarmResetPB": .2, "SteamValveClosed": .25, "SteamValveOpened": .25, "PumpsPressurized": .3, "Pump1PressureOK": .4, "Pump2PressureOK": .4}


def random_run(src, normal, drives, enable, seed, cycles=1500, **fixed):
    """隨機輸入逐週期執行 → (違規清單, 正常啟動次數)。enable = 泵的運轉要求;drives = 有任何一個動作就算運轉的輸出。
    規則:①要求只能在按下啟動的那一個週期由 FALSE 變 TRUE ②沒有要求就沒有任何輸出 ③急停時全部停止。"""
    r, plc, cur = random.Random(seed), VirtualPLC(src, scan_ms=100), dict(normal)
    for k, v in fixed.items():
        plc.set_input(k, v)
    bad, starts, was, pressed = [], 0, False, False
    for n in range(cycles):
        for k in normal:
            if r.random() < 0.33:                                          # 輸入平均每 3 個週期重新決定一次
                cur[k] = normal[k] != (r.random() < RATE.get(k, 0.05))
        for k, v in cur.items():
            plc.set_input(k, v)
        plc.scan()
        out = plc.snapshot()
        on = bool(out[enable])
        if on and not was:
            starts += 1
            if not (cur["StartPB"] and not pressed):
                bad.append((seed, n, "沒有按啟動就開始運轉"))
        if not on and any(out[d] for d in drives):
            bad.append((seed, n, "沒有運轉要求卻有輸出"))
        if not cur["EStopOK"] and any(out[d] for d in (*drives, enable)):
            bad.append((seed, n, "急停時沒有全部停止"))
        was, pressed = on, cur["StartPB"]
    return bad, starts


class NeverStartsByItself(unittest.TestCase):
    FB = read("fb_plant_master.st")
    OFF = {"CoolingWaterPumpSetRunEnable": False, "CoolingTowerRunEnable": False, "MainSteamValveCmd": False}

    def fails(self, src, *steps):
        return failures(unit_test(src, "FB_PlantMaster", {"scan_ms": 100, "steps": [{"set": UNIT, "ms": 200}, *steps]})["steps"])

    def test_closed_switch_lost_while_locked_out_from_standby(self):
        """從來沒有按過啟動:高壓跳脫 → 恢復但沒復歸 → 關到位極限開關斷線。"""
        steps = ({"set": {"HighPressureRelayOK": False}, "ms": 200, "expect": self.OFF}, {"set": {"HighPressureRelayOK": True}, "ms": 200, "expect": self.OFF},
                 {"set": {"SteamValveClosed": False}, "ms": 500, "expect": self.OFF})
        self.assertEqual(self.fails(self.FB, *steps), [])
        self.assertTrue(self.fails(f2a_version(self.FB), *steps))

    def test_trip_from_standby_with_closed_switch_already_lost(self):
        """關到位極限開關先斷線、之後才跳脫。"""
        steps = ({"set": {"SteamValveClosed": False}, "ms": 300, "expect": self.OFF}, {"set": {"SeparatorTrip": True}, "ms": 500, "expect": self.OFF})
        self.assertEqual(self.fails(self.FB, *steps), [])
        self.assertTrue(self.fails(f2a_version(self.FB), *steps))

    def test_running_pumps_continue_until_closed_then_stay_off(self):
        """原本在運轉:跳脫後泵繼續到關到位;接點彈跳不會再啟動。"""
        on = {"CoolingWaterPumpSetRunEnable": True, "MainSteamValveCmd": False}
        self.assertEqual(self.fails(
            self.FB, {"set": {"StartPB": True, "PumpsPressurized": True}, "ms": 300}, {"set": {"StartPB": False, "SteamValveClosed": False, "SteamValveOpened": True}, "ms": 300, "expect": {"RunLamp": True}},
            {"set": {"SeparatorTrip": True}, "ms": 1000, "expect": on}, {"set": {"SeparatorTrip": False, "SteamValveOpened": False}, "ms": 1000, "expect": on},
            {"set": {"SteamValveClosed": True}, "ms": 100, "expect": self.OFF}, {"set": {"SteamValveClosed": False}, "ms": 100, "expect": self.OFF},
            {"set": {"SteamValveClosed": True}, "ms": 100, "expect": self.OFF}), [])

    def test_random_inputs_unit(self):
        src, drives, enable = harness(self.FB, "FB_PlantMaster"), ("MainSteamValveCmd", "CoolingTowerRunEnable"), "CoolingWaterPumpSetRunEnable"
        runs = [random_run(src, UNIT, drives, enable, seed) for seed in range(6)]
        self.assertEqual([b for bad, _ in runs for b in bad], [])
        self.assertGreater(sum(n for _, n in runs), 60)                     # 有真的啟動過,不是因為一直停著才沒有違規
        bad, _ = random_run(harness(f2a_version(self.FB), "FB_PlantMaster"), UNIT, drives, enable, 0)
        self.assertGreater(len(bad), 5)                                     # 同樣的檢查抓得到 F2a 的寫法

    def test_random_inputs_whole_plant(self):
        drives, analog = ("Pump1RunCmd", "Pump2RunCmd", "CoolingTowerFanCmd", "MainSteamValveCmd"), {"SeparatorLevel": 9677, "SeparatorPressure": 16589, "ReturnWaterTemperature": 9677}
        runs = [random_run(read("geothermal.st"), PLANT, drives, "CoolingWaterPumpSetRunEnable", seed, **analog) for seed in range(6)]
        self.assertEqual([b for bad, _ in runs for b in bad], [])
        self.assertGreater(sum(n for _, n in runs), 30)


class Scenarios(unittest.TestCase):
    def test_example_scenarios_catch_the_f2a_version(self):
        name = "鎖定中關到位極限開關斷線 → 已經停的泵不會自己啟動"
        for run, src in ((lambda s: unit_test(s, "FB_PlantMaster", read("fb_plant_master.unit.json"), profile="siemens-s7-1200"), read("fb_plant_master.st")),
                         (lambda s: run_scenario_full(s, json.loads(read("geothermal.scenario.json")), profile="siemens-s7-1200"), read("geothermal.st"))):
            self.assertEqual(failures(run(src)["steps"]), [])
            self.assertTrue(any(name in str(x) for x in failures(run(f2a_version(src))["steps"])))

    def test_no_leftover_latch(self):
        self.assertFalse(re.search("stopAllLatch", read("fb_plant_master.st") + read("geothermal.st")))


if __name__ == "__main__":
    unittest.main()
