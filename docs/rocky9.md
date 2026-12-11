# Rocky Linux 9.8·9.9 폐쇄망에서 보고서 만들기

[프로젝트 홈](../README.md) · [v1.4.11 릴리스 노트](https://github.com/mincheol-jeong/ablestack-capture-report/releases/tag/v1.4.11) · [운영·개발 참고서](reference.md)

Rocky Linux 9.8·9.9 기반의 **ABLESTACK OS**와 일반 Rocky Linux 9.8·9.9 **x86_64**용 RPM입니다. 보고서 프로그램, Chrome for Testing의 Chromium Headless Shell과 ChromeDriver `159.0.8154.59`, Python·curl·한글 글꼴 등 실행 의존성이 들어 있습니다.

터미널에서 `cat /etc/rocky-release`와 `uname -m`을 실행하면 Rocky Linux 버전과 CPU 종류를 확인할 수 있습니다.

## 1. 설치 파일 가져오기

`cat /etc/rocky-release`에 나온 기반 버전을 보고 아래에서 RPM을 고르세요. 폐쇄망이라면 인터넷이 되는 컴퓨터에서 받아 현장이 허용한 방법으로 옮깁니다.

| 설치 환경 | v1.4.11 RPM | 파일 검증 |
| --- | --- | --- |
| **Rocky Linux 9.8 기반** | [`1.4.11-1.el9_8` RPM](https://github.com/mincheol-jeong/ablestack-capture-report/releases/download/v1.4.11/ablestack-capture-report-1.4.11-1.el9_8.x86_64.rpm) | [SHA-256](https://github.com/mincheol-jeong/ablestack-capture-report/releases/download/v1.4.11/ablestack-capture-report-1.4.11-1.el9_8.x86_64.rpm.sha256) |
| **Rocky Linux 9.9 기반** | [`1.4.11-1.el9_9` RPM](https://github.com/mincheol-jeong/ablestack-capture-report/releases/download/v1.4.11/ablestack-capture-report-1.4.11-1.el9_9.x86_64.rpm) | [SHA-256](https://github.com/mincheol-jeong/ablestack-capture-report/releases/download/v1.4.11/ablestack-capture-report-1.4.11-1.el9_9.x86_64.rpm.sha256) |

9.8 전용 RPM은 Rocky Linux 9.8 저장소의 의존성을 담고, 이미 설치된 `glibc`, Python 등의 RPM 버전을 그대로 사용합니다. 누락된 의존성을 채우기 위해 기존 패키지를 교체해야 할 경우 설치를 중단합니다.

RPM과 같은 이름의 `.sha256` 파일도 받았다면 설치 파일을 확인할 수 있습니다. 아래는 9.8 전용 RPM의 예입니다.

```bash
sha256sum -c ablestack-capture-report-1.4.11-1.el9_8.x86_64.rpm.sha256
```

## 2. RPM 설치하기

ABLESTACK OS에서는 RPM 파일을 `aspkg`로 설치합니다. 설치 파일이 있는 폴더에서 받은 RPM에 맞는 명령을 실행하세요. 이미 `root`로 로그인했다면 명령 앞의 `sudo`를 빼면 됩니다.

### Rocky Linux 9.8 전용 RPM

```bash
sudo aspkg -Uvh ./ablestack-capture-report-1.4.11-1.el9_8.x86_64.rpm
```

### Rocky Linux 9.9용 RPM

```bash
sudo aspkg -Uvh ./ablestack-capture-report-1.4.11-1.el9_9.x86_64.rpm
```

일반 Rocky Linux에서는 설치 명령에 `rpm -Uvh`를 사용합니다. 같은 명령으로 기존 버전도 업그레이드할 수 있습니다.

v1.4.11 테스트 RPM을 이미 설치했다면 같은 버전으로 표시되므로 위 설치 명령에 `--replacepkgs`를 추가해 정식 RPM으로 교체하세요.

설치를 마치면 `/usr/share/ablestack/CaptureReport.sh`로 실행할 수 있습니다. 프로그램과 폐쇄망용 패키지 파일은 `/usr/share/ablestack/capture-report/`에 설치됩니다.

Rocky Linux 9.8·9.9 x86_64 컨테이너에서 ABLESTACK OS의 명령어 환경을 재현해 `aspkg` 업그레이드, `aspm` 폐쇄망 의존성 설치, `root`와 일반 사용자의 DOCX·PPTX 생성을 확인했습니다. 9.8 전용 RPM은 의존성 설치 전후 기존 시스템 패키지의 버전이 모두 일치했습니다.

## 3. 터미널에서 설정하고 보고서 만들기

보고서를 저장할 폴더를 만들고 실행하세요. `root`와 일반 사용자 모두 같은 명령을 사용합니다.

```bash
mkdir -p ~/ablestack-report
cd ~/ablestack-report
bash /usr/share/ablestack/CaptureReport.sh
```

1. ABLESTACK OS에서는 `aspkg`로 설치 여부를 확인하고, 빠진 패키지는 `aspm`으로 내장 저장소에서 설치합니다. 일반 Rocky Linux는 기본 패키지 명령을 사용합니다. `root`는 바로 설치하고, 일반 사용자는 이때 `sudo` 비밀번호를 입력해야 할 수 있습니다.
2. 실행할 때마다 **HCI, VM, Standalone** 중 현장 구성을 고릅니다. 이어서 `1` Europa 또는 `2` Diplo를 고른 뒤 작업명, 작업자, 호스트 수, Cube의 IP·포트·계정을 입력합니다. Mold와 Wall 계정도 입력하고, HCI에서는 Glue의 IP·포트·계정을 입력합니다. Wall은 Mold에 입력한 CCVM IP를 사용합니다.
3. 입력을 마치면 바로 캡처를 시작합니다. `output/<실행번호>/` 폴더에서 Word 보고서 `report.docx`와 PowerPoint 보고서 `report.pptx`를 확인할 수 있습니다. 보고서 생성에 Word나 PowerPoint 설치는 필요하지 않습니다.

포트 질문에서 Enter를 누르면 선택한 버전의 기본 포트를 사용합니다. Europa는 Cube `19090`, Glue·Mold `18443`, Wall `18081`에서 모두 HTTPS를 사용합니다. Diplo는 Cube `9090`, Glue `8443`, Mold `8080`, Wall `8081`을 사용합니다. Diplo의 Mold는 HTTP가 기본이며 HTTPS도 선택할 수 있습니다. 현장 포트가 다르면 번호를 직접 입력하세요.

비밀번호 입력은 화면에 표시되지 않으며, 현장 설정과 비밀번호는 이번 실행에만 사용합니다. `ablestack-capture-report` 명령으로도 같은 입력 화면을 열 수 있습니다.

캡처 시작 시 내장 ChromeDriver 버전과 실제 브라우저 세션의 Chromium 버전을 확인합니다. 기존 시스템 브라우저 패키지가 있으면 버전을 표시하며 CaptureReport는 자체 브라우저를 사용합니다.

내장 Chromium이 Cockpit 터미널에 필요한 WebGL2를 초기화하지 못하면 소프트웨어 렌더러를 시도합니다. 전환에 성공하면 콘솔에 사용 중인 렌더러가 표시됩니다. Cube·SCVM·CCVM 터미널에서 `java --version`도 조회하며, Java가 없는 장비에서는 나머지 조회 결과를 그대로 캡처합니다.

업그레이드 후에는 콘솔에서 Chromium 버전 바로 아래에 새 프로그램 버전이 표시되는지 확인할 수 있습니다.

```text
Chromium 159.0.8154.59
ablestack-capture-report v1.4.11
```

`root`로 실행하면 보고서 파일의 소유자는 `root`입니다. ChromeDriver와 Chromium은 RPM이 만든 `ablestack-capture` 시스템 계정으로 실행하며, Chromium의 기본 샌드박스를 사용합니다. 이전 버전의 `site.json`과 `site.backup-*.json`에 비밀번호가 들어 있을 수 있으니 작업 폴더를 확인해 정리하세요.

HA(고가용성)와 네트워크 이중화 같은 기능 테스트는 현장에서 직접 수행하고, 결과는 사용할 Word 또는 PowerPoint 보고서에 직접 작성하세요.

Word와 PowerPoint 모두 표지 다음에 **구축 구성 및 캡처 항목** 표가 나옵니다. 표의 열은 구성 요소, 장비명, IP, 포트, 캡처 항목입니다. 장비명과 접속 주소는 실행 시 입력한 설정을 따릅니다. Wall은 Mold의 CCVM IP와 별도로 입력한 Wall 포트를 사용합니다. [보고서 예시](../README.md#보고서-예시)

## 설치 파일을 다시 만드는 방법

인터넷에 연결된 Rocky Linux 9.9 x86_64에서 저장소를 내려받고 프로젝트 폴더에서 실행합니다.

```bash
sudo bash linux/build-offline.sh 9.9
sudo bash linux/build-offline.sh 9.8
```

첫 번째 명령은 9.9용 `el9_9` RPM을, 두 번째 명령은 9.8 전용 `el9_8` RPM을 `dist/`에 만듭니다. 빌드할 때 Rocky Linux와 EPEL 저장소에서 패키지를 받습니다. 대상 PC에는 완성된 RPM만 옮겨 설치합니다. 설치된 `/usr/share/ablestack/capture-report/rpm-manifest.tsv`에서 포함된 RPM의 버전, 아키텍처, 소스 RPM 이름과 라이선스를 확인할 수 있습니다. [Rocky Linux 저장소 안내](https://docs.rockylinux.org/uk/teams/rel_eng/repo/) · [EPEL ChromeDriver 패키지](https://packages.fedoraproject.org/pkgs/chromium/chromedriver/)

같은 Rocky Linux 버전용으로 검증된 기존 설치 RPM이 있으면, 빌드할 때 `CAPTURE_RPM_BUNDLE`에 그 RPM의 절대 경로를 지정해 안에 들어 있는 의존성 패키지를 재사용할 수 있습니다. 이 경우에도 빌드 도구 준비에는 인터넷 연결이 필요합니다.
