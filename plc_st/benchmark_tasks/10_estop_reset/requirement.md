加工機的緊急停止與安全復歸(PROGRAM)。

- `estop_ok` 為緊急停止按鈕的**常閉接點**(TRUE = 正常、FALSE = 緊急停止被按下或斷線)。
- `door_closed` 為安全門開關(TRUE = 門已關)。
- 安全狀態 `safety_ok`:上電時為 FALSE;緊急停止觸發時立即變 FALSE 並栓鎖。
  只有在 `estop_ok` 為 TRUE 時按下 `reset`(**上升緣**)才會變回 TRUE;
  在緊急停止期間就一直按住 `reset`,放開急停後**不得**自動復歸(必須重新按一次)。
- 馬達 `motor`:`safety_ok` 且 `door_closed` 時按 `start` 啟動並自保持,按 `stop` 停止。
  緊急停止或開門時馬達立即停止,復歸/關門後**不得自動重新啟動**,需再按 `start`。
- 緊急停止指示燈 `estop_lamp`:`safety_ok` 為 FALSE 時亮;其中 `estop_ok` 仍為 FALSE 時恆亮,
  `estop_ok` 已恢復但尚未復歸時以 1 Hz 閃爍(亮 0.5 秒、滅 0.5 秒),提示操作員按復歸。
