#!/bin/bash
set -euo pipefail

app=$(dirname -- "$(readlink -f -- "$0")")

query=aspkg
manager=aspm
if ! type -P aspkg >/dev/null && ! type -P aspm >/dev/null &&
   ! grep -qi ablestack /etc/os-release 2>/dev/null; then
    query=rpm
    manager=dnf
fi
if ! package_query=$(type -P "$query"); then
    printf '패키지 설치 여부를 확인할 %s 명령을 찾을 수 없습니다.\n' "$query" >&2
    exit 1
fi

echo '캡처에 필요한 패키지 설치 여부를 확인하고 있습니다.'
target=$(<"$app/rocky-target")
system_browser=$("$package_query" -q --qf '%{NAME} %{VERSION}-%{RELEASE}\n' chromium chromedriver 2>/dev/null || true)
if [[ -n "$system_browser" ]]; then
    printf '시스템 브라우저 패키지 확인\n%s\n' "$system_browser"
fi
printf '이 보고서는 내장 Chromium·ChromeDriver %s를 사용합니다.\n' "$(<"$app/browser/version")"
mapfile -t packages < "$app/packages.txt"
missing=()
for package in "${packages[@]}"; do
    if ! "$package_query" -q --quiet --whatprovides "$package"; then
        missing+=("$package")
    fi
done
if (( ${#missing[@]} )); then
    if ! package_manager=$(type -P "$manager"); then
        printf '누락된 패키지를 설치할 %s 명령을 찾을 수 없습니다.\n' "$manager" >&2
        exit 1
    fi
    installer=("$package_manager")
    if (( EUID != 0 )); then
        if ! command -v sudo >/dev/null; then
            echo '첫 패키지 설치에는 sudo가 필요합니다. 현장 관리자에게 문의하세요.' >&2
            exit 1
        fi
        installer=(sudo -- "${installer[@]}")
    fi
    repo=ablestack-capture-report-offline
    keys="file://$app/keys/RPM-GPG-KEY-Rocky-9 file://$app/keys/RPM-GPG-KEY-EPEL-9"
    options=(--noplugins)
    action=install
    if [[ "$target" == 9.8 ]]; then
        installed=$("$package_query" -qa --qf '%{NAME},')
        options=(
            --setopt=plugins=True --setopt="pluginpath=$app/dnf-plugins"
            --setopt="pluginconfpath=$app/dnf-plugins" --setopt=obsoletes=False --nobest
            --setopt="$repo.excludepkgs=${installed%,}"
        )
        action=capture-report-install-only
    fi
    echo 'RPM에 포함된 로컬 저장소에서 필요한 패키지를 설치합니다.'
    "${installer[@]}" -y "${options[@]}" --disablerepo='*' --refresh \
        --repofrompath="$repo,file://$app/rpms" --enablerepo="$repo" \
        --setopt=install_weak_deps=False --setopt="$repo.gpgcheck=True" --setopt="$repo.gpgkey=$keys" \
        "$action" "${missing[@]}"
fi

exec "$app/launcher" "$@"
