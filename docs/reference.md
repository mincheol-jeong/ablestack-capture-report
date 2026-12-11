# 운영·개발 참고서

[프로젝트 홈](../README.md) · [Windows 처음 사용하기](quickstart.md) · [Linux 설치 가이드](rocky9.md) · [v1.4.11 릴리스 노트](https://github.com/mincheol-jeong/ablestack-capture-report/releases/tag/v1.4.11)

## Windows EXE 설정과 명령줄

지원 대상은 Windows 10 이상과 Windows Server 2019 이상의 x64 환경입니다. Windows 10·11과 Windows Server 2022에서 실행을 확인했습니다. Windows Server 2019 등 그 밖의 지원 대상 버전은 해당 환경에서 실행 테스트가 필요합니다.

관리 화면에 접속할 수 있는 Windows x64 PC에 `CaptureReport.exe`를 복사합니다. 더블클릭할 때마다 현장 설정 화면이 열립니다. HCI, VM, Standalone 중 하나를 고른 직후 `1` Europa 또는 `2` Diplo를 선택합니다. 이어서 폐쇄망 여부, Windows 버전, 캡처용 브라우저를 입력합니다. 호스트 수, Cube별 IP와 포트, 마스터 호스트, Mold IP와 포트, 서비스 계정을 입력합니다. Wall은 Mold에 입력한 CCVM IP를 사용하며 포트와 계정을 입력합니다. Cube 계정을 호스트마다 다르게 쓰면 각 호스트의 이름, IP, 포트, 아이디, 비밀번호를 차례로 입력합니다. HCI에서는 Glue의 IP·포트·계정도 입력합니다. SCVM 접속은 호스트 순서에 따라 정해진 SSH 별칭을 사용합니다.

포트에서 Enter를 누르면 [선택한 ABLESTACK 버전의 기본 포트](../README.md#기본-접속-포트)를 사용합니다. 현장 포트가 다르면 직접 입력합니다. IP는 IPv4 또는 IPv6 주소를 입력합니다.

새 현장 설정에서 신뢰되지 않는 HTTPS 인증서 허용의 기본값은 `y`입니다. 인증서 검증을 적용하려면 `n`을 입력합니다.

작업명과 작업자는 보고서 첫 페이지에 표시합니다. 입력이 끝나면 바로 캡처를 시작합니다. 입력한 설정과 비밀번호는 표준 입력 파이프로 캡처 프로그램에 전달해 이번 실행에만 사용합니다. DOCX, PPTX, 원본 PNG, 대상별 결과는 EXE 옆 `output/<실행번호>/`에 저장됩니다.

`CaptureReport.exe`에는 Python, Playwright, greenlet, 캡처용 Chromium과 브라우저 지원 파일이 들어 있습니다. 패키지는 실행 파일 끝의 ZIP에 저장되며, 폐쇄망 모드에서 사용자 캐시에 설치할 때 읽습니다. 인터넷 연결 모드는 필요한 패키지를 처음 사용할 때 공식 배포처에서 내려받습니다. 두 모드 모두 설치용 압축 파일의 SHA-256을 확인합니다. 이후 실행에서도 보관된 프로그램 파일과 패키지의 전체 파일 목록과 SHA-256을 검사하고, 검증에 실패한 캐시는 검증된 원본으로 새로 준비합니다. Windows 10 모드의 자동 브라우저 선택은 Edge, Chrome 순이며 Windows 11 모드는 Chrome, Edge 순입니다. 둘 다 없으면 캡처용 Chromium을 사용합니다. 관리자 권한이나 ChromeDriver는 필요하지 않습니다.

콘솔은 현재 Windows 사용자의 표시 언어가 한국어이면 한국어, 그 외에는 영어로 표시됩니다. 한국어 Windows에서도 영어 콘솔이 필요하면 PowerShell에서 `$env:ABLESTACK_CONSOLE_LANGUAGE = "en"`을 실행한 뒤 EXE를 실행합니다.

Windows 버전은 `auto`로 감지하거나 `10`, `11`을 지정할 수 있습니다. Windows 10 모드에서 브라우저가 자동 또는 Edge로 설정되어 있고 Playwright를 시작하지 못하면, 설치된 Microsoft Edge를 DevTools 대체 모드로 시작합니다. 캡처 전용 프로필과 로컬 프로세스 간 파이프를 사용합니다. 대체 모드에서는 `설치된 Microsoft Edge 사용 (DevTools 대체 모드)`가 표시됩니다.

명령줄의 `--browser`, `--network`, `--windows`로 이번 실행에 사용할 브라우저, 폐쇄망 여부, Windows 호환 모드를 지정할 수 있습니다. 통합 EXE의 기본값은 브라우저 자동 선택, 폐쇄망, Windows 버전 자동 감지입니다. Chrome 또는 Edge를 직접 지정하면 해당 브라우저의 설치가 필요합니다.

PowerShell에서 패키지를 미리 준비하거나, 이번 실행의 입력 옵션과 결과 폴더를 지정할 수 있습니다.

```powershell
.\CaptureReport.exe --install
.\CaptureReport.exe --install --network offline --windows 10
.\CaptureReport.exe --install --network online --windows auto
.\CaptureReport.exe --browser edge
.\CaptureReport.exe --browser chrome
.\CaptureReport.exe --operator "홍길동"
.\CaptureReport.exe --check
.\CaptureReport.exe --out .\output
```

캐시는 `%LOCALAPPDATA%\ABLESTACK\CaptureReport`에 있습니다. 같은 버전의 캐시는 전체 파일 검증을 통과하면 재사용합니다. 캡처 프로그램 파일과 패키지는 별도로 저장하므로 EXE를 업데이트해도 같은 버전의 패키지를 재사용합니다. 인터넷 연결 모드에서는 패키지 준비에 Python 배포 서버, PyPI 파일 서버와 Playwright 브라우저 CDN을 사용합니다.

## 소스에서 Windows EXE 빌드

Go 1.23 이상과 Python 3를 준비합니다. macOS와 Linux에서도 다음 명령으로 Windows x64 실행 파일을 만들 수 있습니다. 내장 패키지를 처음 준비할 때는 인터넷 연결이 필요합니다.

저장소의 [VERSION](../VERSION) 파일은 빌드할 RPM과 Windows·Linux 캡처 콘솔에 표시할 프로그램 버전을 지정합니다.

```bash
CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -tags offline -trimpath -ldflags="-s -w" -o dist/.CaptureReport-launcher.exe .
python3 prepare_offline_packages.py --launcher dist/.CaptureReport-launcher.exe --output dist/CaptureReport.exe
```

## Linux에서 실행 준비

Rocky Linux 9.8·9.9 기반 x86_64의 폐쇄망 설치에는 [배포용 RPM](rocky9.md)을 사용합니다. RPM 설치 후 작업 폴더에서 `/usr/share/ablestack/CaptureReport.sh`를 실행합니다. 필요한 패키지는 내장된 로컬 저장소에서 준비하며, 실행할 때마다 현장 설정을 터미널에서 입력받습니다.

ABLESTACK OS에서는 `aspkg -Uvh`로 RPM을 설치합니다. 실행 스크립트는 설치된 패키지를 `aspkg`로 확인하고 누락된 패키지를 `aspm`으로 설치합니다. 명령이 필요하지만 찾을 수 없으면 해당 명령의 이름을 표시하고 중단합니다.

Rocky Linux 9.8 기반은 `1.4.11-1.el9_8` RPM을 사용합니다. 누락된 의존성을 채우기 위해 기존 glibc, Python 등 설치된 패키지의 버전 변경이나 제거가 필요하면 설치를 중단합니다. Rocky Linux 9.9 기반은 `1.4.11-1.el9_9` RPM을 사용합니다.

관리 PC에서 대상 주소에 접속할 수 있어야 합니다. Python 3.9 이상, curl, Chromium 또는 Google Chrome, 호환되는 ChromeDriver가 필요합니다. 별도의 pip 패키지나 Microsoft Office는 필요하지 않습니다.

RPM으로 설치한 도구는 `root`와 일반 사용자 모두 실행할 수 있습니다. `root`로 실행하면 보고서는 `root` 권한으로 저장되고, ChromeDriver와 브라우저는 `ablestack-capture` 시스템 계정으로 실행됩니다. RPM은 내장 Chromium과 ChromeDriver의 버전을 확인한 다음 캡처합니다.

일반 Rocky Linux에서 소스를 직접 실행할 때 필요한 패키지 설치 예시입니다. 이 방법은 EPEL 저장소에 접속할 수 있는 환경에서 사용합니다.

```bash
sudo dnf install epel-release
sudo dnf install python3 curl chromium chromedriver
chromedriver --version
chromium-browser --version
```

RPM 설치본은 배포 파일에 포함된 Chromium과 ChromeDriver를 사용합니다. 소스에서 Python CLI를 직접 실행할 때 브라우저와 드라이버를 지정하려면 아래 환경 변수를 사용합니다. 보고서 템플릿은 `Noto Sans CJK KR`을 사용합니다. 한글이 제대로 표시되지 않으면 캡처 PC와 보고서를 열거나 변환하는 PC의 한글 글꼴을 확인합니다.

```bash
export CHROME_BIN=/path/to/chrome
export CHROMEDRIVER=/path/to/chromedriver
```

## 고급 설정 파일을 직접 지정하는 경우

화면 선택자나 별도 대시보드 URL을 지정할 때는 구성에 맞는 예시를 직접 복사해 사용할 수 있습니다. 아래는 HCI 예시입니다.

```bash
install -m 600 hci.example.json capture-settings.json
vi capture-settings.json
```

VM은 `vm.example.json`, Standalone은 `standalone.example.json`을 사용합니다. 예시 IP는 캡처할 장비의 주소로 바꾸고, 비밀번호는 각 계정의 `password_env`에 지정한 환경 변수로 제공합니다.

Windows에서는 `.\CaptureReport.exe --config .\capture-settings.json`으로 직접 지정한 파일을 사용합니다. 포트를 생략한 IP 항목에는 기본 포트를 적용합니다.

| 항목 | 입력 방법 |
|---|---|
| `project` | 표지의 `<작업명> 구축 완료 보고서`에 들어갈 작업명입니다. |
| `operator` | 표지에 표시할 작업자입니다. 명령줄의 `--operator`로 이번 보고서의 작업자를 지정할 수 있습니다. |
| `deployment_type` | `hci`, `vm`, `standalone` 중 하나입니다. |
| `network_mode` | Windows EXE의 패키지 준비 방식입니다. `offline`은 폐쇄망, `online`은 인터넷 연결입니다. |
| `windows_version` | Windows EXE의 브라우저 호환성 모드입니다. 문자열 `"auto"`, `"10"`, `"11"` 중 하나입니다. |
| `accounts` | 계정 이름마다 `username`과 비밀번호를 제공할 환경 변수 이름인 `password_env`를 지정합니다. |
| `hosts` | 호스트마다 항목을 하나씩 추가합니다. 각 항목의 `name`은 보고서에 표시합니다. |
| `ip` 또는 `url` | IP만 입력하면 표 아래 기본 주소를 사용합니다. `url`을 입력하면 해당 주소를 우선 사용합니다. |
| `port` | 1~65535 사이의 정수입니다. 생략하면 서비스 기본 포트를 사용합니다. 전체 `url`을 쓰는 경우에는 URL 안에서 포트를 지정합니다. |
| `ccvm_ip` | 생략하면 Mold의 주소를 CCVM 주소로 사용합니다. `services.wall`에 주소를 생략하면 이 CCVM 주소와 Wall 포트로 접속합니다. |
| `account` | 사용할 `accounts` 키입니다. 생략하면 종류별로 `cockpit`, `glue`, `mold`, `wall`을 사용합니다. |
| `services` | 구성별 공통 대시보드를 입력합니다. Glue는 활성 대시보드 주소나 VIP, Mold와 Wall은 CCVM의 각 서비스 주소를 사용합니다. |
| `timeout_seconds` | 화면 이동 또는 조건 한 단계의 최대 대기 시간입니다. 기본값은 45초입니다. 대상 객체에 지정하면 그 대상에 우선 적용합니다. |
| `settle_seconds` | 대상 요소가 표시된 뒤 그래프가 그려질 시간을 추가합니다. 각 대상에 초 단위로 지정합니다. |

### 설치 상세 캡처

- `capture_details`가 `true`이면 각 호스트와 서비스에 한 번씩 로그인하고 같은 세션에서 여러 화면을 캡처합니다. Cube와 Mold, Glue의 화면 주소는 각 대상의 IP 또는 URL을 기준으로 생성합니다.
- Mold·Glue 목록은 화면의 페이지당 표시 개수를 사용합니다. 한 페이지가 화면 높이를 넘으면 상단과 하단을 각각 브라우저 화면 전체로 캡처합니다. 하단에는 표의 원래 열 제목과 마지막 행, 합계, 페이지 번호가 들어가며 실제 페이지 컨트롤은 표 아래에 표시합니다. 목록이 두 화면을 넘으면 처음과 끝에 해당하는 화면을 저장합니다. 분할 PNG는 `Mold-가상머신-01-상단.png`, `Mold-가상머신-01-하단.png`처럼 저장하며 PPTX에도 같은 페이지 번호와 위치를 표시합니다. 다음 페이지는 현재 페이지의 캡처가 끝난 뒤 엽니다.
- Mold의 물리 네트워크 목록은 Zone 다음에 캡처합니다. 목록에서 확인한 각 물리 네트워크의 트래픽 유형(Guest, Management, Public, Storage) 중 화면에 있는 유형만 엽니다. 상세 제목과 PNG 파일명에는 물리 네트워크 이름과 트래픽 유형이 들어갑니다. 페이지가 나뉘면 페이지 번호와 상단·하단도 기록합니다.
- `master_host`에 `hosts`에 입력한 마스터 호스트의 `name`을 지정합니다. CCVM은 이 호스트에서 `ssh ccvm`으로 접속해 수집합니다. HCI의 SCVM은 `hosts` 순서대로 첫 번째 호스트에서 `ssh scvm1`, 두 번째에서 `ssh scvm2`, 세 번째에서 `ssh scvm3`처럼 접속합니다. 이전 설정의 `hosts[].scvm_ssh` 값은 무시합니다. `services.glue`에는 활성 Glue 대시보드의 IP나 VIP와 웹 계정 참조를 넣습니다.
- Cube·SCVM·CCVM 터미널에서 `uname -r`, `aspkg -qa | grep cloudstack`, `aspkg -qa | grep ca-certificate`, `java --version`을 실행하고 결과를 한 화면에 담습니다. 패키지 조회에 일치하는 결과가 없거나 Java 버전을 확인할 수 없으면 터미널에 표시합니다. SCVM·CCVM은 해당 Cube 계정의 SSH 설정을 사용하며, 비밀번호나 호스트 키 확인 입력 없이 접속할 수 있어야 합니다.
- Diplo에서는 `/system/terminal`을 직접 열어 셸 입력을 기다립니다. 입력이 준비되지 않을 때만 Cockpit 메뉴를 시도하고, 터미널 프레임에서 명령 출력과 완료를 확인합니다. Cube·SCVM·CCVM은 각각 새 셸에서 조회합니다. 실패 원인은 콘솔과 `results.json`에서 확인할 수 있습니다.
- Rocky Linux RPM의 내장 Chromium에서는 첫 Cockpit 세션에서 WebGL2를 검사합니다. 기본 렌더러로 초기화할 수 없으면 브라우저를 소프트웨어 렌더러로 다시 열고, 성공한 설정을 이후 Cockpit 세션에 적용합니다.
- Wall의 상세 캡처는 `services.wall`의 주소와 포트에서 종합 대시보드, 호스트 종합현황, 가상머신 종합현황을 엽니다. 호스트 IP와 Cube 포트는 `hosts`에서 가져옵니다. CCVM 지표 주소는 Mold의 호스트 주소를 기본으로 사용하며, 별도 IP가 필요하면 최상위 `ccvm_ip`를 입력합니다. 가상머신 종합현황의 기본 경로는 `/d/fec03xz3etj40e/6aa8fea`이며 그룹과 가상머신 모두 `$__all`로 조회합니다. 현장별 대시보드는 `services.wall.dashboards`의 `overview`, `hosts`, `vms`에 `/d/UID/이름`으로 지정할 수 있습니다.

**기존 JSON에서 IP만 지정했을 때의 기본 주소**

| 대상 | 기본 주소 |
|---|---|
| Cube Cockpit | `https://호스트IP:19090/` |
| Glue | `https://SCVM-IP:18443/` |
| Mold | `http://CCVM-IP:18080/client/` |
| Wall | `https://CCVM-IP:18081/` (로그인 `/login`) |

기존 파일의 기본 주소는 호환성을 위해 위 표를 따릅니다. Mold에 IP를 지정하면서 접속 방식을 바꾸려면 `scheme`에 `http` 또는 `https`를 지정하고, 포트가 다르면 `port`를 입력합니다. 전체 `url`을 직접 지정하는 방식도 사용할 수 있습니다. 사설 CA를 사용하는 경우 관리 PC의 Chromium이 해당 CA를 신뢰하도록 설정합니다. 시험 대상에 한해 `"allow_untrusted_tls": true`로 해당 브라우저 세션의 인증서 검사를 완화할 수 있습니다.

**호스트별 포트, 화면, 계정이 다른 경우**

다음은 `hosts` 배열의 항목 하나입니다. `accounts`에 `cube02` 계정을 추가합니다. ABLESTACK 플러그인 화면을 캡처하려면 브라우저에서 해당 메뉴를 연 뒤 주소창의 URL을 입력합니다. 아래 예시는 Cockpit의 `/ablestack` 메뉴를 엽니다. 현재 플러그인에서는 초기 상태 확인 안내가 실제 상태 요약으로 바뀌면 캡처합니다.

```json
{
  "name": "Cube 02",
  "url": "https://192.0.2.12:19090/ablestack",
  "account": "cube02",
  "login_url": "https://192.0.2.12:19090/",
  "settle_seconds": 4
}
```

**Wall 화면 하나만 사용할 경우**

`capture_details`를 사용하지 않는 설정에서 `services.wall.url`에 로그인 후 열어 둔 대시보드의 전체 URL을 복사합니다. 루트 주소를 입력하면 해당 계정에 설정된 홈 화면을 엽니다. 아래 UID와 제목은 예시입니다.

```json
{
  "name": "Wall 종합 대시보드",
  "login_url": "https://wall.example.com:18081/login",
  "url": "https://wall.example.com:18081/d/actual-uid/overview?from=now-1h&to=now",
  "expected_route": "/d/actual-uid/",
  "selectors": {"ready": "[data-testid*='Panel content'] canvas"},
  "ready_text": "호스트 현황",
  "settle_seconds": 5
}
```

**고급 설정의 비밀번호 입력**

`password_env`에 지정한 변수를 실행 전에 설정합니다. 아래 예시는 Bash에서 비밀번호를 화면에 표시하지 않고 입력받습니다.

```json
{"username": "cube-admin", "password_env": "CUBE_REPORT_PASSWORD"}
```

```bash
export CUBE_REPORT_PASSWORD="$(python3 -c 'from getpass import getpass; print(getpass("Cockpit 비밀번호: "))')"
```

## 설정 확인과 Linux 실행

RPM을 설치했다면 보고서를 저장할 폴더에서 다음 명령을 사용합니다. `--check`는 로그인 없이 설정과 캡처 대상을 확인합니다. 실행에 필요한 패키지가 빠졌다면 스크립트가 먼저 내장 저장소에서 설치합니다.

```bash
ablestack-capture-report capture-settings.json --check
ablestack-capture-report capture-settings.json --out ./output
```

소스 폴더에서 직접 실행할 때는 다음 명령을 사용합니다.

```bash
# 실제 로그인 없이 구성과 캡처 대상을 확인합니다.
python3 capture_report.py capture-settings.json --check

# 로그인하고 원본 PNG, Word와 PowerPoint 보고서를 만듭니다.
python3 capture_report.py capture-settings.json --out ./output
```

실행할 때마다 별도 폴더가 생성됩니다.

| 출력물 | 내용 |
|---|---|
| `output/<실행번호>/screenshots/*.png` | 캡처에 성공한 원본 화면입니다. 파일명 예시는 `Cube#1-개요.png`, `Glue-물리디스크.png`, `Mold-요약.png`입니다. |
| `output/<실행번호>/report.pptx` | 표지에 작업명과 편집 가능한 작성 정보 표가 들어갑니다. 상세 슬라이드는 캡처 화면을 왼쪽에 크게 배치하고 오른쪽에 확인 항목, 대상 주소, 기록 시각을 표시합니다. 실패한 화면에는 사유가 표시됩니다. |
| `output/<실행번호>/report.docx` | A4 표지, 화면별 확인 목적, 번호가 붙은 원본 캡처, 실패 사유와 현장 증빙이 들어 있습니다. |
| `output/<실행번호>/results.json` | 대상별 성공 여부, 시각, PNG 상대 경로 또는 실패 사유를 기록합니다. |
| `output/<실행번호>/evidence/*.png` | `verification_evidence`에 등록한 현장 증빙 PNG의 사본입니다. |

종료 코드는 모두 성공하면 `0`, 실패한 대상이 있는 보고서를 생성하면 `1`, 설정 또는 출력 오류가 발생하면 `2`입니다. 대상 주소를 기록할 때는 스킴, 호스트, 포트만 사용합니다. 로그인 자격 증명과 URL의 경로, 쿼리 및 해시는 메타데이터에서 제외합니다. 원본 PNG에는 브라우저 화면에 표시된 정보가 들어갑니다.

두 보고서 모두 표지 다음에 구성 요소, 장비명, IP, 포트, 캡처 항목을 담은 **구축 구성 및 캡처 항목** 표를 표시합니다. 여러 호스트가 있으면 Cube 구성 요소 셀을 병합합니다. Glue는 HCI에서만 표시되며, SCVM 터미널은 캡처가 완료되면 해당 Cube의 캡처 항목에 들어갑니다. PowerPoint 표가 한 슬라이드에 들어가지 않으면 열 제목을 반복해 다음 슬라이드에 이어서 표시합니다. [보고서 예시](../README.md#보고서-예시)

## 현장 시험 사진 추가

HA(고가용성), 네트워크 이중화, 전원 이중화 같은 기능 테스트는 작업자가 현장에서 직접 수행합니다. 시험이 끝나면 사용할 Word 또는 PowerPoint 보고서에 결과를 직접 작성하세요.

시험 중 찍은 사진을 보고서 생성 시 함께 넣으려면 `verification_evidence`에 PNG를 등록합니다. 등록 순서대로 사진 한 장당 슬라이드 한 장이 추가됩니다.

아래 배열을 직접 지정할 설정 파일의 최상위 객체에 추가합니다. `png`의 상대 경로는 그 설정 파일이 있는 폴더를 기준으로 해석합니다. `note`에는 실제 관찰 결과나 시험 단계를 입력할 수 있습니다. `category`는 `설치`, `네트워크 이중화`, `물리 전원 케이블 이중화`, `HA(고가용성)` 중 하나입니다.

```json
"verification_evidence": [
  {
    "category": "설치",
    "name": "Mold Zone 요약",
    "png": "evidence/mold-zone.png"
  },
  {
    "category": "네트워크 이중화",
    "name": "호스트 #1 관리 네트워크 포트 상태",
    "png": "evidence/cube01-management.png",
    "note": "시험 전 화면"
  }
]
```

## 현장 UI에 맞추는 방법

브라우저는 호스트나 서비스별로 새 세션을 열고 일반 아이디·비밀번호 폼에 로그인합니다. 상세 캡처에서는 로그인한 세션에서 해당 호스트나 서비스의 여러 화면을 캡처합니다. Windows EXE는 Playwright로 브라우저를 제어하고, 조건에 따라 Edge 대체 모드를 사용합니다. Linux CLI는 curl로 관리 PC 내부의 ChromeDriver에 명령을 보내고, WebDriver의 PNG 응답을 원본 파일로 저장합니다. WebDriver는 관리 PC의 임시 포트에서 실행 후 종료합니다.

| 증상 | 확인할 항목 |
|---|---|
| Cube 개요 대신 ABLESTACK 메뉴가 필요합니다. | `hosts[].url`에 해당 메뉴의 실제 URL을 입력하고 `selectors.ready`에 해당 메뉴의 상태값 요소를 지정합니다. Cockpit은 상위 문서와 보이는 1단계 iframe을 검사합니다. `selectors.frame`을 입력하면 일치하는 iframe 안에서만 준비 조건을 확인합니다. |
| 로그인 입력란이나 버튼을 찾지 못합니다. | 일반 로그인 폼인지 확인합니다. 브라우저 개발자 도구로 아이디·비밀번호·버튼 요소를 확인한 뒤 `selectors.user`, `password`, `submit`에 CSS 선택자를 입력합니다. |
| Mold 도메인이 필요합니다. | `services.mold.domain`에 도메인 값을 입력합니다. 입력란이 다른 버전에서는 `selectors.domain`도 지정합니다. |
| 로그인 후 화면이 계속 실패합니다. | `url`에 목표 화면의 실제 주소, `login_url`에 같은 사이트의 로그인 페이지를 입력합니다. 두 주소의 스킴, 호스트, 포트가 같아야 합니다. Glue가 다른 SCVM으로 넘기면 실제 활성 주소를 입력합니다. |
| 빈 화면·원하지 않는 탭이 찍힙니다. | `selectors.ready`를 현재 화면에 표시되는 상태값이나 그래프 요소로 좁히고, `ready_text`에는 같은 문서에서 확인할 텍스트를 지정합니다. `expected_route`로 경로 또는 해시 일부를 검증할 수 있습니다. Wall 기본값은 패널 내부의 Canvas, 이미지 역할의 SVG, 표 또는 통계 요소를 찾습니다. 다른 방식으로 표시되는 패널에는 `selectors.ready`를 지정합니다. |
| 패널 로딩이 길거나 끝나지 않습니다. | `settle_seconds`, `timeout_seconds`를 조정합니다. 계속 회전하는 정상 위젯이 있으면 `selectors.busy`를 실제 로딩 표시로 좁힙니다. |
| 로그인 화면이 비동기로 전환됩니다. | `selectors.authenticated`로 로그인 후 같은 사이트에서 표시되는 요소를 확인할 수 있습니다. `selectors.login_error`에 인증 실패 메시지 요소를 지정하면 해당 메시지가 나타날 때 바로 실패로 기록합니다. |
| 인증서 오류 페이지 또는 추가 인증 화면이 나옵니다. | 인증서 신뢰, 로그인 권한과 계정 정책을 확인합니다. 외부 SSO, OTP, 최초 비밀번호 변경, 다단계 로그인 자동화는 이 버전의 지원 범위 밖입니다. |

예를 들어 상세 화면의 CSS를 바꾸려면 해당 대상 객체에 다음 필드를 넣습니다. 선택자는 실제 화면에 맞게 입력합니다.

```json
{
  "selectors": {
    "user": "input[name='username']",
    "password": "input[type='password']",
    "submit": "button[type='submit']",
    "ready": "#target-dashboard .host-status",
    "busy": "#target-dashboard .loading-overlay"
  }
}
```

## 관리 PC 기능 시험

```bash
python3 selftest.py
```

로컬 시험용 로그인 페이지에 실제 브라우저로 접속합니다. HCI 3호스트 전체 성공 및 두 번째 호스트 인증 실패, VM·Standalone 2호스트, HCI 공통 대시보드 전용, 접속 오류와 로딩 시간 초과를 시험합니다. iframe의 상태값과 Wall 그래프가 표시된 시점의 PNG를 검사합니다. 대상별 실패 사유, 인증 정보 제외, PPTX 장수와 이미지 비율, 현장 제출 증빙 첨부, 하단 캡션과 작업 결과 영역 제거를 검증합니다. 결과는 `selftest-output/`에 저장합니다.

터미널만 시험하려면 `python3 selftest.py --case terminal`을 실행합니다. 주소를 직접 여는 경로와 Cockpit 메뉴로 다시 시도하는 경로에서 Cube·SCVM·CCVM의 Java 조회 명령과 화면 캡처를 확인합니다. Rocky Linux 9.9 RPM 빌드에서는 추가로 실제 Cockpit 터미널에서 소프트웨어 렌더러와 Java 조회를 검사합니다.

## EXE에 포함된 외부 구성 요소

폐쇄망용 EXE는 Python, Playwright, greenlet, Chromium Headless Shell, Playwright의 FFmpeg 및 Windows 도구를 포함합니다. 각 파일의 버전과 원본 다운로드 주소는 [패키지 목록](../windows-packages.json)에서 확인할 수 있습니다.

[릴리스의 third-party-notices.zip](https://github.com/mincheol-jeong/ablestack-capture-report/releases/latest/download/third-party-notices.zip)에는 구성 요소의 라이선스 고지와 FFmpeg 관련 소스 자료가 들어 있습니다. 함께 배포하는 Playwright FFmpeg는 GNU LGPL 2.1 적용 빌드입니다. [FFmpeg 라이선스](https://ffmpeg.org/legal.html)

## 참고

- [W3C WebDriver](https://www.w3.org/TR/webdriver/)
- [EPEL ChromeDriver 패키지](https://packages.fedoraproject.org/pkgs/chromium/chromedriver/)
- [ABLESTACK Cube 웹 콘솔](https://docs.ablecloud.io/latest/admin-guide/cube/cube-admin-guide-ablestack-hci/)
- [Mold 기반 CloudStack UI 로그인 경로](https://docs.cloudstack.apache.org/en/latest/adminguide/ui.html)
