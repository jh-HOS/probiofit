# ProBio Fit 모바일 개발 빌드

H1에서 [Capacitor 9](https://capacitorjs.com/docs/getting-started)를 선택하고 CLI·core·Android·iOS를 9.2.0으로 고정했다. Node 24 이상이 필요하다. 개발용 앱 ID는 `dev.probiofit.app`이다. 스토어 등록 전에 ID와 기본 아이콘을 확인한다.

저장소 루트에서 예제 KB로 준비한다. 이미 E5 산출물이 있으면 두 번째 명령을 생략할 수 있다.

```sh
npm ci
node web/scripts/build-channels.mjs --dev
cd mobile
npm ci
npm run sync
```

[Capacitor 설정](https://capacitorjs.com/docs/config)의 webDir을 채널별로 지정한다. 채널 이름과 KB 해시를 검사하고 복사된 모든 원본 파일을 바이트 단위로 비교한다. 채널을 지정하지 않은 cap sync 직접 실행은 피한다. 외부 탐색 허용 목록은 기본값인 빈 배열로 유지한다(아래 H2).

## H1-b 번들 검증

루트와 mobile의 npm 의존성, E5 채널 산출물, Playwright Chromium·WebKit이 준비된 상태에서 저장소 루트에서 실행한다.

```sh
npm --prefix mobile run test:bundle
```

동기화 후 세 채널의 KB·번들 해시를 검사한다. Android와 iOS 프로젝트에 복사된 public 폴더를 각각 로컬 HTTP로 열어 Chromium과 WebKit의 390×844 화면에서 시작 → 성인 확인 → 조건 입력 → 결과를 확인한다. 예제 입력은 p1-glucose-d2를 쓰고 화면에 표시된 KB 버전을 manifest와 대조한다. 결과 상태와 카드별 균주·등급 순서가 두 브라우저에서 같아야 통과한다.

이 검사는 네이티브 앱 실행, WebView 브리지, 앱 내부 URL 처리를 검증하지 않는다.

## H2 앱 보안 설정

- meta CSP: `web/scripts/build-channels.mjs`가 번들 lint 뒤 `web/out` 임시 복사본의 모든 HTML의 charset 바로 뒤에 `<meta http-equiv="Content-Security-Policy">`를 넣는다(`web/scripts/csp.mjs`, 호스팅 헤더와 같은 정책에서 `frame-ancestors`만 뺌). 세 채널 트리 해시가 같아야 하므로 웹 채널에도 들어간다.
- 외부 탐색: `capacitor.config.js`에 `server`(url·allowNavigation·cleartext)를 두지 않는다. Capacitor 9.2.0은 이때 앱 밖 최상위 탐색과 `target=_blank`를 시스템 브라우저로 넘긴다(Android `Bridge.launchIntent`, iOS `WebViewDelegationHandler`). iOS가 허용하는 하위 프레임 외부 탐색은 CSP가 막는다.
- 검사: 저장소 루트에서 `npm --prefix mobile run test:security`. 동기화 후 정적 검사(HTML마다 meta CSP 하나·첫 스크립트 전·인라인 해시 전부 허용, 네이티브 설정에 server 없음, 평문 HTTP·ATS 예외 없음, 의존성은 Capacitor 9.2.0 네 패키지뿐(탐색을 가로채는 플러그인 없음))와 Chromium·WebKit 검사(결과·404 화면 CSP 위반 0, 앱 밖 링크는 https·mailto, https는 새 창·noopener, 눌러도 앱 화면 유지, 외부 iframe·fetch·인라인 스크립트 차단과 요청 0)를 한다.
- 시스템 브라우저로 실제 열리는지는 네이티브 실행에서만 확인된다(아래 시뮬레이터 확인에 포함).

## H3 앱다운 이동·오프라인

- 하단 탭(`web/src/app/site-shell.tsx`): 홈과 안내 뷰(서비스 소개·개인정보 처리방침·문의, ON 빌드면 선정 기준)를 화면 아래에 고정한다. 세 채널이 같은 번들이라 웹에도 보인다.
- 뒤로 가기(`web/src/app/back-nav.ts`): 결과 → 입력(초안 유지) → 연령 → 시작, 안내 뷰는 닫기, 미성년 차단은 새 세션. 히스토리에는 입력값 없는 표지 하나만 두고 URL은 `/` 그대로다. 시작 화면에서는 표지를 없애 다음 뒤로 가기가 앱을 닫는다.
- 네이티브: Capacitor 코어는 뒤로 버튼을 다루지 않아(`@capacitor/app` 몫) 의존성 추가 없이 Android `MainActivity`가 뒤로 버튼을 WebView 히스토리로 보내고, iOS `CapacitorView.swift`의 `AppBridgeViewController`가 가장자리 스와이프 뒤로 가기를 켠다. 두 코드는 이 환경에서 컴파일하지 못했다.
- 검사: 저장소 루트에서 `npm --prefix mobile run test:nav`. KB 준비 뒤 오프라인으로 바꾸고 요청 0인 채로 전체 흐름·탭·뒤로 가기(연달아 두 번, 시작 화면 앞으로 가기 포함)를 Chromium·WebKit에서 확인한다. 앱은 기기에 든 번들을 열어 첫 로드도 네트워크를 쓰지 않는다(H2 검사의 외부 요청 0).

## H4 운영 제한 기기 보관

- 앱은 번들 안 `status.json`(빌드 시점 사본)이 아니라 호스팅 상태 파일을 시작할 때 한 번 읽는다(`web/src/app/operating-status.ts`). 앱 판별은 `window.Capacitor.isNativePlatform()` 또는 Capacitor 기본 출처(`capacitor://localhost`, `https://localhost`)이고, 웹은 같은 출처 `/status.json`을 그대로 읽는다.
- URL은 빌드 env `PROBIOFIT_STATUS_URL`(`https://…/status.json`). 번들 상수·meta CSP `connect-src`·`build-manifest.json`의 `status_url`이 같은 값을 쓴다. 발행 빌드는 필수(`.invalid` 거절), `--dev`는 `https://status.probiofit.invalid/status.json`이라 개발 앱은 늘 조회 실패 경로를 탄다. 앱인데 URL이 없으면 조회 실패로 처리한다. 호스팅(Vercel, 발행 앱의 URL은 `https://probiofit.vercel.app/status.json`)은 `prepare-hosting`이 `/status.json`에 `Access-Control-Allow-Origin: *`·`max-age=60`을 붙인다.
- 기기에 남는 값은 localStorage 키 `probiofit:operating-status` 하나이며, 값은 검사를 통과한 상태 파일 네 키뿐이다(중지·제품 끄기·공지가 있을 때만, 정상 확인이면 지움, 손상되면 지움). 조회 실패면 이 값과 빌드 제한 중 더 엄격한 쪽으로 진행하고 "최신 운영 상태를 확인하지 못함"을 표시한다.
- 검사: 저장소 루트에서 `npm --prefix mobile run test:status`. 앱 public 폴더를 Chromium·WebKit으로 열고 Capacitor를 흉내 내어 상태 URL을 가로챈다. 정상 → 저장 0, 공지 상태로 전체 흐름 뒤 기기 저장소(local·session·IndexedDB·Cache·쿠키)에 상태 키 하나뿐, 중지 뒤 연결 실패·잘못된 JSON에도 중지 유지, 해제 뒤 실패면 빌드 제한, 손상된 저장값 삭제, 시작마다 상태 요청 1건을 본다.
- 네이티브 WebView의 localStorage 유지·CORS 응답·`window.Capacitor` 주입은 시뮬레이터에서 확인한다(아래).

## J5 세 채널 골든 비교

- 로컬 검사: 저장소 루트에서 `npm --prefix mobile run test:golden -- --record docs/rehearsals/J5-<날짜>.md`. 동기화 후 웹 채널(`dist/channels/web`, Chromium·Firefox·WebKit)과 Android·iOS public(Chromium·WebKit 390×844)에 골든 KB(`engine/golden/kb.json`)를 붙여 골든 시나리오 14개를 화면으로 넣는다. 끝 화면(결과 섹션·카드 순서·등급, 빈 결과 사유, 차단 문구, KB 버전, 경고 위치·문구, 제품 섹션 0개)을 `engine/golden/expected`와 비교해 결과 일치표를 쓴다. 비교 식은 `web/scripts/golden-view.mjs`(웹 G3 e2e-golden과 공용)다. 제품 OFF 빌드가 아니면 시작하지 않는다.
- 일치표의 실기기 열(iOS·Android)은 결과 파일이 없으면 "보류"다. 아래 절차로 채운다(H5·H6, NFR-12 iOS 1대·Android 1대 이상).

### 실기기 골든 확인 절차(H5·H6)

1. 골든 KB로 개발 채널을 만들고 동기화한다(같은 KB 버전끼리 비교). 골든 KB는 테스트용 가상 근거라 발행하지 않는다.

   ```sh
   node web/scripts/build-channels.mjs --dev --kb engine/golden/kb.json
   npm --prefix mobile run sync
   ```
2. 위 "시뮬레이터 실행 확인"과 같은 방법으로 실기기에 개발 빌드를 설치한다. Capacitor 9.2.0은 개발 빌드에서 WebView 원격 디버깅을 켠다(`webContentsDebuggingEnabled` 선언 주석). Android는 USB 디버깅 후 PC Chrome `chrome://inspect`, iOS는 기기 설정의 Safari 웹 속성을 켜고 Mac Safari 개발자 메뉴에서 앱 WebView를 연다.
3. 기기 화면을 손으로 눌러 시나리오마다 진행한다. 입력 순서는 J5 기록의 "실기기 입력 순서" 표에 있다. 개발 빌드는 상태 파일 URL이 `.invalid`라 "최신 운영 상태를 확인하지 못함"이 보이는 것이 정상이다.
4. 끝 화면(결과·미성년 차단·연령 미선택은 확인 버튼이 꺼진 연령 화면)에서 `node mobile/test-golden.mjs --print-reader`가 출력한 식을 원격 콘솔에 붙여 넣고, 나온 JSON 문자열을 시나리오 ID 아래에 모은다.

   ```json
   { "device": "기종", "os": "OS 버전", "kb_version": "0.0.1",
     "results": { "p1-glucose-d2": { "view": {}, "warnings": {}, "products": 0 } } }
   ```
5. 저장소 루트에서 `npm --prefix mobile run test:golden -- --device ios=<파일> --device android=<파일> --record docs/rehearsals/J5-<날짜>.md`로 표를 다시 쓴다. KB 버전이 다르거나 시나리오가 빠지면 불일치로 나온다. 결과 파일에는 가상 입력의 화면 결과만 들어가며 실제 건강정보는 넣지 않는다.
6. 끝나면 `node web/scripts/build-channels.mjs --dev`로 예제 KB 채널을 다시 만든다(웹 테스트는 예제 KB 기준).

## H8 스토어 제출 패키지 점검

- 저장소 루트에서 `npm --prefix mobile run test:store`(동기화·SDK 없이 파일만 읽음). 권한·Info.plist·의존성이 "데이터 수집 안 함" 답과 어긋나거나 앱 ID·이름·버전이 플랫폼끼리 다르면 실패한다. 개발용 앱 ID, Capacitor 기본 아이콘·스플래시, 릴리스 서명·Apple 팀 미설정은 "제출 전" 항목으로 보고하고, `-- --release`면 실패로 바꾼다.
- 양식 답안 근거·심사 메모·제출 순서는 [`docs/store-submission.md`](../docs/store-submission.md).

## 시뮬레이터 실행 확인

- Android SDK와 가상 기기가 있는 환경에서 mobile 폴더의 `npm run sync -- android` 실행 후 Android Studio에서 android 폴더를 열고 Run을 누른다.
- macOS에서 `npm run sync -- ios` 실행 후 Xcode로 ios/App/App.xcodeproj를 열고 시뮬레이터에서 Run을 누른다. 다른 OS에서는 iOS 웹 파일 복사만 수행한다.
- iOS 시뮬레이터 첫 실행에서 화면이 뜨는지 먼저 본다. 앱 출처가 `capacitor://localhost`라 meta CSP의 `'self'`가 JS·kb.json에 맞는지는 브라우저 검사로 확인되지 않았다. 빈 화면이면 Safari 웹 속성의 CSP 오류를 확인하고 `csp.mjs`에 출처를 명시하는 방안을 검토한다(세 채널 공통으로 들어감).
- 두 플랫폼에서 결과 화면의 외부 링크(PubMed·NCBI)를 눌러 시스템 브라우저로 열리고 앱 화면이 그대로인지 확인한다(H2).
- 비행기 모드에서 앱을 처음부터 열어 전체 흐름을 마치고, Android 뒤로 버튼·iOS 가장자리 스와이프로 결과 → 현재 건강 상태 → 정보 입력 → 시작, 시작에서 한 번 더 누르면 앱이 닫히는지(Android) 확인한다. 하단 탭이 홈 표시줄·내비게이션 바에 가리지 않는지 본다(H3).
- 상태 파일(H4): 호스팅 URL로 빌드한 앱을 온라인으로 한 번 열어 정상 시작을 보고, 호스팅 상태를 중지로 바꿔 다시 연 뒤 비행기 모드로 앱을 완전히 종료·재실행해 중지 안내와 "최신 운영 상태를 확인하지 못함"이 함께 보이는지 확인한다.
- 두 플랫폼에서 시작 화면, 정보 입력·현재 건강 상태 화면, 결과의 KB 버전과 build-manifest.json 일치를 확인하고 기기·OS·결과를 세션 기록에 남긴다.
