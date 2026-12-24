"""測試共用:L5X 常式的行。F2 起 MainRoutine 多了「第一次掃描把非 RETAIN 變數設回初值」的區塊(tests/test_f2.py 專門驗證),
只關心原本本體的測試用 without_reset() 去掉它。"""


def without_reset(rows):
    k = next((i for i, x in enumerate(rows) if x.strip() == "IF S:FS THEN"), None)
    return rows if k is None else rows[:k - 1] + rows[rows.index("END_IF;", k) + 1:]
