# 스토어 제출 준비(H8, PRD §6.4 제출 서류 행)

H8은 1주차 OQ-32 조건과 2주차 말 채널 게이트(§11.2)를 통과했을 때만 진행한다. 이 문서는 사람이 스토어 양식을 채울 때 쓸 **코드에서 확인한 사실**과 답안 초안, 제출 패키지 점검 결과를 모은다. 양식 제출, 계정·서명, 아이콘 제작, 법적 문안 확정은 사람(R1·R4)이 한다(SESSION_PLAN 사람 작업 "스토어 제출 서류 준비 및 제출").

스토어 화면의 문항 이름과 세부 요건은 이 환경에서 확인하지 않았다(UNVERIFIED, OQ-41). 제출할 때 각 콘솔의 현재 문항에 맞춰 옮긴다.

## 1. 패키지 점검

저장소 루트에서 `npm --prefix mobile run test:store` 실행. 동기화·SDK·브라우저 없이 저장소 파일만 읽는다. 제출 직전에는 `-- --release`를 붙여 아래 "제출 전" 항목이 하나라도 남으면 종료 1이 되게 한다.

| 구분 | 검사 | 12-14 결과 |
|---|---|---|
| 실패(양식 답과 모순) | Android 권한 INTERNET 하나뿐, uses-feature 없음 | 통과 |
| 실패 | iOS Info.plist에 `NS…UsageDescription`·ATS 예외·백그라운드 모드 없음 | 통과 |
| 실패 | 의존성은 `@capacitor/*`뿐(수집 SDK 없음) | 통과 |
| 실패 | 앱 ID(Capacitor·Android applicationId·namespace·package_name·iOS bundle id), 앱 이름, 버전(versionName = MARKETING_VERSION) 일치 | 통과: `dev.probiofit.app`, ProBio Fit, 1.0 |
| 제출 전 | 앱 ID가 개발용 표기 `dev.probiofit…` | 남음: 등록 ID 확정(등록 뒤 바꿀 수 없음) |
| 제출 전 | 아이콘·스플래시가 Capacitor 템플릿과 바이트 동일 | 남음: Android 26/26, iOS 4/4 |
| 제출 전 | Android 릴리스 서명(`signingConfig`) | 남음: 업로드 키는 저장소 밖에 보관 |
| 제출 전 | iOS `DEVELOPMENT_TEAM` | 남음: Xcode에서 계정 팀 지정 |

빌드 번호(versionCode·CURRENT_PROJECT_VERSION)는 지금 1이다. 업로드할 때마다 올린다. 앱 ID를 바꾸면 `capacitor.config.js`, `android/app/build.gradle`(namespace·applicationId), `strings.xml`, Java 패키지 경로(`dev/probiofit/app`), `project.pbxproj`를 함께 바꾸고 `test:store`로 일치를 확인한다.

## 2. 데이터 사실(양식 답의 근거)

| 사실 | 근거 |
|---|---|
| 입력한 조건(나이·성별·관심 영역·약·상태)은 기기 메모리에서만 계산하고 전송하지 않는다 | 엔진은 번들 안 순수 함수(`engine/`), 입력 뒤 요청 0(`web/scripts/e2e-network.mjs`, `e2e-privacy.mjs`) |
| 앱이 보내는 요청은 시작 때 호스팅 `status.json` GET 1건뿐이다. 요청에 입력값·식별자·쿠키가 없다 | `web/src/app/operating-status.ts`, `mobile/test-app-status.mjs`(시작마다 1건), 화면·KB는 앱 번들에서 읽음(`test:nav` 오프라인 요청 0) |
| 기기에 남는 값은 localStorage `probiofit:operating-status` 하나이고 운영 상태 파일의 네 키(중지·제품 끄기·공지)뿐이다 | `operating-status.ts`, `test:status`(local·session·IndexedDB·Cache·쿠키 검사) |
| 분석·광고·추적·오류 수집 SDK와 제3자 스크립트가 없다 | 의존성 Capacitor 4개(`test:security`, `test:store`), meta CSP `default-src 'none'`·`script-src 'self'` |
| 기기 권한(카메라·위치·연락처·사진 등)을 요청하지 않는다 | `test:store` |
| 외부 링크(PubMed 등)는 사용자가 누를 때만 시스템 브라우저로 연다. 문의는 `mailto:`로 사용자의 메일 앱이 보낸다 | H2(`test:security`), `info-pages.tsx` 문의 |
| 계정·로그인·결제·광고·사용자 게시물이 없다 | MVP 범위(부록 C.5) |
| 19세 미만은 자기 확인 게이트에서 차단한다 | `web/src/app/start-flow.tsx`(G1, `e2e-ag.mjs`) |
| 전체 기능이 오프라인에서 동작한다 | `test:nav`(비행기 모드 흐름), 앱에 KB 포함 |

`android:allowBackup="true"`(템플릿 기본)로 기기 백업에 들어갈 수 있는 앱 데이터는 위 운영 상태 키뿐이다.

## 3. 양식 답안 초안

**개인정보 처리방침 URL(두 스토어 필수)**: 지금 처리방침은 웹 `/` 안의 인앱 뷰라(G7 결정, AC-1.3c) 직접 열리는 URL이 없다. 사용자 결정(12-14): 제출 때 사용자가 처리방침 URL을 직접 마련해 양식에 입력한다. 저장소에는 별도 페이지를 만들지 않는다. 앱 안 문안(`info-pages.tsx` "개인정보 처리방침", G12 검토)과 내용이 어긋나지 않게 한다.

**Apple App Privacy**: "데이터를 수집하지 않음". 근거는 2절이다. 호스팅 서버가 `status.json` 요청의 IP를 접근 기록에 남기는지와 그것이 Apple 정의의 "수집"인지는 호스팅 설정을 보고 R1이 판단한다(UNVERIFIED). 추적(ATT) 없음.

**Google Play 데이터 보안**: 수집·공유 데이터 없음, 전송 암호화(HTTPS만, 평문 HTTP 거부: `test:security`), 계정이 없어 삭제 요청 경로는 해당 없음. IP 판단은 Apple과 같게 맞춘다(UNVERIFIED).

**연령 등급 설문**: 폭력·성적 내용·도박·사용자 간 소통·위치 공유·구매 없음. 건강 관련 정보(연구 근거·주의 안내)를 보여 주며 의료 진단·처방을 하지 않는다. 앱 안에서 19세 미만을 차단한다(PRD §6.4 "연령 등급 설문(19세 이상 자기 확인 게이트)"). 스토어 등급이 낮게 나와도 앱 게이트는 그대로 둔다.

**수출 규정(iOS)**: 앱 코드는 운영체제의 HTTPS만 쓰고 자체 암호화가 없다. 면제 대상인지와 `ITSAppUsesNonExemptEncryption` 키 추가 여부는 App Store Connect 문항을 보고 정한다(UNVERIFIED). 키를 넣으면 `test:store`의 Info.plist 검사를 함께 고친다.

**심사 메모(§6.4 앱 심사 거절 행)**:

> ProBio Fit은 사람이 검수한 프로바이오틱스 균주 연구 정보를 앱 안에 담아 오프라인에서도 전체 기능(조건 입력, 안전 분기, 결과·근거 카드)이 동작합니다. 하단 탭과 뒤로 가기로 이동하고 외부 출처는 시스템 브라우저로 엽니다. 로그인·결제·광고가 없고 입력은 기기 밖으로 나가지 않습니다. 19세 미만은 시작 화면에서 차단됩니다. 진단·치료·복용량 안내를 하지 않으며 결과 화면에 의사·약사 상담 안내가 있습니다.

## 4. 제출 순서(사람)

1. 게이트 확인: OQ-32 조건, §11.2 채널 게이트, KB v1.0 동결(4주차 3일차, §6.4).
2. 위 결정·제작 항목 처리: 앱 ID 확정, 아이콘·스플래시 교체, 처리방침 URL(사용자가 직접 입력), 문의 주소(빌드 env `PROBIOFIT_CONTACT_EMAIL`, 없으면 문의 화면이 "미정").
3. 발행 KB로 세 채널 빌드(`build-channels.mjs --expect-sha256 … --since …`, `PROBIOFIT_STATUS_URL` 호스팅 값) → `npm --prefix mobile run sync` → `test:bundle`·`test:security`·`test:nav`·`test:status`·`test:golden` → `test:store -- --release` 통과.
4. Android Studio에서 서명된 AAB, Xcode에서 Archive를 만들어 내부 테스트(H7)로 먼저 올리고 실기기 골든(H5·H6, `mobile/README.md`)을 채운다.
5. 3절 답안으로 양식을 채워 제출하고, 심사 상태는 관리자 대시보드 운영 현황(D5 `POST /ops/store/{ios|android}`)에 적는다.
