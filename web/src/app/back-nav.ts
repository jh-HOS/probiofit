"use client";

import { useEffect, useRef } from "react";

// 뒤로 가기(H3, PRD §6.4 앱다운 이동): 브라우저·Android 뒤로 버튼·iOS 스와이프를 앱 안 한 단계 뒤로로 바꾼다.
// 히스토리에는 입력값 없는 표지 항목 하나만 둔다(URL "/" 그대로, state는 Next state + pbf, AC-1.2·e2e-privacy).
// 뒤로 갈 곳이 있는 화면(정보 입력·건강 상태·결과·안내 뷰)이 하나라도 열려 있으면 표지를 두고, 뒤로 가기가
// 표지를 소비하면 가장 위 화면의 onBack을 부른다. onBack이 true(그 화면에 아직 뒤로 갈 곳이 남음)거나
// 아래 화면이 있으면 그 자리에서 표지를 다시 둔다(렌더를 기다리지 않아 연달아 눌러도 앱을 벗어나지 않음).
// 처음 화면에 돌아오면 표지를 없애 다음 뒤로 가기가 앱을 닫는다(Android)·이전 페이지로 간다(웹).

type Entry = { current: () => boolean };
const stack: Entry[] = [];
let marked = false;
let skipPop = false;
let listening = false; // 한 번 달고 떼지 않는다(마지막 화면이 닫힐 때 부른 back의 popstate도 받아야 함)

// Next 앱 라우터는 __NA가 없는 state로 이동하면 페이지를 새로 고치므로(app-router handlePopState)
// 표지는 Next의 state를 그대로 이어받고 pbf만 더한다(앞으로 가기로 표지에 와도 같은 화면을 복원).
function mark() {
  history.pushState({ ...history.state, pbf: 1 }, "");
  marked = true;
}

function sync() {
  if (stack.length > 0 && !marked) {
    mark();
  } else if (stack.length === 0 && marked) {
    marked = false;
    skipPop = true; // 우리가 부른 back이 만드는 popstate는 무시한다
    history.back();
  }
}

function onPop() {
  if (skipPop) {
    skipPop = false;
    return;
  }
  // 앞으로 가기로 표지에 왔으면(처음 화면에서만 가능) 화면은 그대로 두고 표지 상태만 맞춘다
  marked = Boolean(history.state?.pbf);
  if (marked) return;
  const top = stack.at(-1);
  if (!top) return;
  if (top.current() || stack.length > 1) {
    mark();
  }
}

/** active인 동안 뒤로 가기를 받는다. 나중에 켜진 화면이 먼저 받는다.
 * onBack은 뒤로 간 뒤에도 이 화면이 active로 남으면 true를 돌려준다. */
export function useBack(active: boolean, onBack: () => boolean) {
  const ref = useRef(onBack);
  ref.current = onBack;
  useEffect(() => {
    if (!active) return;
    if (!listening) addEventListener("popstate", onPop);
    listening = true;
    stack.push(ref);
    sync();
    return () => {
      stack.splice(stack.indexOf(ref), 1);
      sync();
    };
  }, [active]);
}
