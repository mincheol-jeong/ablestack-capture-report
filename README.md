# ABLESTACK 구축 완료 보고서

ABLESTACK 관리 화면을 캡처해 **Word와 PowerPoint 구축 완료 보고서**를 만드는 도구입니다. 한 번 실행하면 두 보고서에 같은 원본 화면과 확인 항목이 들어갑니다. Word에는 화면별 확인 목적과 기록 내용을 문장으로 자세히 설명합니다.

## 최신 배포 파일

**v1.4.11**의 Windows EXE와 Linux RPM입니다. Linux는 ABLESTACK OS의 기반 버전이나 일반 Rocky Linux의 버전에 맞는 파일을 선택하세요. **[v1.4.11 릴리스 노트](https://github.com/mincheol-jeong/ablestack-capture-report/releases/tag/v1.4.11)** · [전체 버전별 변경 사항](https://github.com/mincheol-jeong/ablestack-capture-report/releases)

| 실행 환경 | 다운로드 | 설치·실행 가이드 |
| --- | --- | --- |
| Windows 10 이상, Windows Server 2019 이상 (x64) | [CaptureReport.exe](https://github.com/mincheol-jeong/ablestack-capture-report/releases/download/v1.4.11/CaptureReport.exe) | [Windows 처음 사용하기](docs/quickstart.md) |
| Rocky Linux 9.8 기반 (x86_64) | [`1.4.11-1.el9_8` RPM](https://github.com/mincheol-jeong/ablestack-capture-report/releases/download/v1.4.11/ablestack-capture-report-1.4.11-1.el9_8.x86_64.rpm) | [Linux 설치 가이드](docs/rocky9.md) |
| Rocky Linux 9.9 기반 (x86_64) | [`1.4.11-1.el9_9` RPM](https://github.com/mincheol-jeong/ablestack-capture-report/releases/download/v1.4.11/ablestack-capture-report-1.4.11-1.el9_9.x86_64.rpm) | [Linux 설치 가이드](docs/rocky9.md) |

Windows 10·11과 Windows Server 2022는 이전 배포본에서 실행을 확인했습니다. v1.4.11은 Windows Server 2022에서 두 형식의 보고서 생성을 확인했습니다. Windows Server 2019 등 그 밖의 지원 대상 버전은 해당 환경에서 실행 테스트가 필요합니다.

v1.4.11은 Rocky Linux 내장 Chromium에서 WebGL2가 초기화되지 않으면 소프트웨어 렌더러를 시도해 Diplo Cockpit 터미널을 열 수 있도록 개선했습니다. Cube·SCVM·CCVM 터미널에는 `java --version` 결과도 추가됩니다. 캡처를 시작하면 콘솔에서 브라우저 버전 바로 아래에 `ablestack-capture-report v1.4.11`이 표시됩니다.

이 도구는 Microsoft Office 없이 폐쇄망에서 보고서를 생성합니다. Linux는 Rocky Linux 9.8·9.9 컨테이너에서 폐쇄망 설치와 두 형식의 보고서 생성을 확인했습니다. 9.8용 RPM은 설치된 `glibc`와 Python 등 기존 시스템 패키지의 버전을 보존합니다.

## 빠르게 시작하기

### Windows

1. 위 표에서 `CaptureReport.exe`를 받고 작업 폴더에 넣습니다. 폐쇄망이라면 인터넷이 되는 PC에서 받아 허용된 방법으로 옮깁니다.
2. ABLESTACK 관리 화면에 접속할 수 있는 Windows PC에서 EXE를 더블클릭합니다. 현장 구성, 작업명, 장비 IP와 로그인 정보를 입력합니다.
3. EXE 옆 `output/<실행번호>/`에서 `report.docx` 또는 `report.pptx`를 엽니다.

인터넷 연결 환경과 폐쇄망에서 같은 EXE를 사용합니다. 폐쇄망에서는 EXE에 들어 있는 패키지를 사용하며, 자동 브라우저 선택은 설치된 Chrome·Edge 또는 내장 Chromium을 사용합니다. Windows는 매 실행에서 사용할 캐시의 파일 내용을 검사합니다. 콘솔은 Windows 사용자 표시 언어에 따라 한국어 또는 영어로 표시됩니다.

### ABLESTACK OS와 Rocky Linux

1. `cat /etc/rocky-release`로 기반 버전을 확인하고 위 표에서 해당 RPM을 받습니다.
2. ABLESTACK OS에서는 `aspkg -Uvh`, 일반 Rocky Linux에서는 `rpm -Uvh`로 받은 RPM을 설치하거나 업그레이드합니다. [설치 명령 예시](docs/rocky9.md#2-rpm-설치하기)
3. 보고서를 저장할 폴더에서 `bash /usr/share/ablestack/CaptureReport.sh`를 실행합니다. `root`와 일반 사용자 모두 같은 명령을 사용합니다. ABLESTACK OS에서는 `aspkg`로 설치 여부를 확인하고, 빠진 패키지는 `aspm`으로 내장 저장소에서 설치합니다.
4. 설정 입력이 끝나면 작업 폴더의 `output/<실행번호>/`에서 `report.docx` 또는 `report.pptx`를 엽니다.

### 기본 접속 포트

| ABLESTACK 버전 | Cube | Glue | Mold | Wall |
| --- | --- | --- | --- | --- |
| **1 Europa** | HTTPS `19090` | HTTPS `18443` | HTTPS `18443` | HTTPS `18081` |
| **2 Diplo** | HTTPS `9090` | HTTPS `8443` | HTTP `8080` 또는 HTTPS 선택 | HTTPS `8081` |

Windows와 Linux 모두 구성 유형을 고른 직후 ABLESTACK 버전을 고릅니다. 실행할 때마다 현장 설정과 로그인 정보를 입력합니다. 포트 질문에서 Enter를 누르면 기본값을 사용하며, 현장 포트가 다르면 직접 입력합니다. 입력값은 이번 실행에만 사용합니다.

## 보고서 예시

두 보고서의 표지에는 작업명과 함께 작업자, 구성 유형, 작성 시각이 편집 가능한 표로 들어갑니다.

표지 다음의 **구축 구성 및 캡처 항목** 표에는 구성 요소, 장비명, IP, 포트, 첨부한 화면이 들어갑니다. 입력한 호스트명과 접속 설정을 사용하며, 여러 Cube 호스트는 하나의 Cube 항목으로 묶입니다. HCI 구성에서는 Glue가 추가되고, SCVM 터미널은 캡처가 완료되면 해당 Cube의 캡처 항목에 표시됩니다.

- **Word** 본문은 화면별 확인 목적을 설명하고 원본 화면 아래에 그림 번호와 화면 이름을 붙입니다.
- **PowerPoint**는 상세 슬라이드 왼쪽에 캡처를 크게 배치하고, 오른쪽 **작업 상세 정보**에 확인 항목, 대상 주소, 기록 시각을 표시합니다.

캡처 원본은 `screenshots`, 대상별 결과는 `results.json`에서 확인할 수 있습니다.

![Cube 호스트와 Glue, Mold, Wall의 장비명·IP·포트·캡처 항목을 담은 PowerPoint 표](docs/images/report-example.png)

*테스트 데이터로 생성한 HCI 구성 요약 슬라이드입니다.*

## 어떤 화면이 들어가나요?

| 화면 | 수집 내용 |
| --- | --- |
| **Cube** | 호스트별 개요, 저장소, 네트워크, ABLESTACK, 터미널. HCI는 호스트별 SCVM 터미널도 수집합니다. CCVM 터미널은 지정한 마스터 호스트에서 한 번 수집합니다. |
| **Mold** | 대시보드, 가상머신, 네트워크, 템플릿, 인프라 정보. 존재하는 물리 네트워크와 트래픽 유형도 캡처합니다. |
| **Wall** | 종합 대시보드, 호스트 종합현황, 가상머신 종합현황을 수집합니다. |
| **Glue** | HCI에서 대시보드, 클러스터 호스트, 물리 디스크, 스토리지 디바이스, 데이터 풀을 수집합니다. |

Mold와 Glue는 목록의 마지막 페이지까지 캡처합니다. 한 페이지가 한 화면에 들어가지 않으면 상단과 하단을 보고서에 넣습니다. 실패한 화면은 보고서와 `results.json`에서 사유를 확인할 수 있습니다.

## 수동으로 작성하는 기능 테스트

HA(고가용성) 테스트와 네트워크 이중화 테스트 등은 작업자가 현장에서 직접 수행해야 합니다. 시험 결과는 작업자가 구축 완료 보고서에 직접 작성합니다.

## 필요한 문서 찾기

이 가이드는 기본 구축 완료 보고서 양식을 바탕으로 작성했습니다.

| 하고 싶은 일 | 읽을 문서 |
| --- | --- |
| 처음 다운로드하고 Word와 PowerPoint 보고서 만들기 | [Windows 처음 사용하기](docs/quickstart.md) |
| 폐쇄망 Rocky Linux 9.8·9.9에서 설치하고 보고서 만들기 | [Linux 설치 가이드](docs/rocky9.md) |
| 설정 파일 수정, 터미널 수집, 결과 해석 | [운영·개발 참고서](docs/reference.md) |
| 소스에서 Windows EXE나 Linux RPM 빌드 | [Windows EXE 빌드](docs/reference.md#소스에서-windows-exe-빌드) · [Linux RPM 빌드](docs/rocky9.md#설치-파일을-다시-만드는-방법) |

기본 실행은 입력한 설정이나 비밀번호를 파일에 저장하지 않습니다. 이전 버전에서 생성한 `site.json`과 `site.backup-*.json`에는 비밀번호가 들어 있을 수 있으므로 작업 폴더를 확인해 정리하세요.
