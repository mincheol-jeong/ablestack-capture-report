#!/usr/bin/env bash
set -euo pipefail

source /etc/os-release
if [[ ${ID:-} != rocky || ${VERSION_ID%%.*} != 9 || $(uname -m) != x86_64 ]]; then
    echo 'Rocky Linux 9 x86_64에서 이 파일을 빌드하세요.' >&2
    exit 1
fi
if (( EUID != 0 )); then
    echo '빌드는 관리자 권한으로 실행하세요.' >&2
    exit 1
fi
target=${1:-9.9}
case "$target" in
    9) target=9.9 ;;
    9.8|9.9) ;;
    *) echo '빌드 대상은 9.8 또는 9.9입니다.' >&2; exit 2 ;;
esac
source_rpm=${CAPTURE_RPM_BUNDLE:-}
if [[ -n "$source_rpm" ]]; then
    source_rpm=$(readlink -f -- "$source_rpm")
fi

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
capture_version=$(<VERSION)
[[ "$capture_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
output_dir=$PWD/dist
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

bundle=$work/bundle
rpmbuild_dir=$work/rpmbuild
install -d "$bundle"/{app,browser,keys,rpms} "$rpmbuild_dir/SOURCES" "$output_dir"
cp -- VERSION browser.py capture_pages.py capture_report.py config.py console_text.py report.py word_report.py \
    layout.docx layout.pptx hci.example.json vm.example.json standalone.example.json "$bundle/app/"
install -m 0755 linux/CaptureReport.sh "$bundle/CaptureReport.sh"
printf '%s\n' "$target" > "$bundle/rocky-target"

cat > "$bundle/packages.txt" <<'EOF'
python3
/usr/bin/curl
google-noto-sans-cjk-ttc-fonts
alsa-lib
cups-libs
gtk3
libXcomposite
libXdamage
libXrandr
libxkbcommon
mesa-libgbm
nss
EOF
mapfile -t packages < "$bundle/packages.txt"

build_dependencies=(createrepo_c epel-release golang rpm-build unzip)
if [[ -n "$source_rpm" ]]; then
    build_dependencies+=(cpio)
fi
dnf -y --noplugins --disablerepo='*' --enablerepo=baseos,appstream,extras \
    install "${build_dependencies[@]}"
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o "$bundle/launcher" .

browser_version=159.0.8154.59
browser_url="https://storage.googleapis.com/chrome-for-testing-public/$browser_version/linux64"
fetch_browser() {
    local package=$1 digest=$2
    curl --fail --location --retry 3 --proto '=https' --proto-redir '=https' \
        --output "$work/$package.zip" "$browser_url/$package.zip"
    printf '%s  %s\n' "$digest" "$work/$package.zip" | sha256sum --check
    unzip -q "$work/$package.zip" -d "$bundle/browser"
    chmod 0755 "$bundle/browser/$package/${package%-linux64}"
}
fetch_browser chrome-headless-shell-linux64 175781202ddace36fc99c5f7ea3d610bb43a6e0bebe318ac61fd4480b0d3f693
fetch_browser chromedriver-linux64 2c0b1f0fb3d0cbbdbb53616616c28826126e50edf83ef6f52f2688278f8c5c17
printf '%s\n' "$browser_version" > "$bundle/browser/version"

# An empty RPM database includes dependencies that happen to be present on the build host.
download_packages() {
    local root=$1
    shift
    dnf -y --noplugins --installroot="$root" --releasever=9 \
        --setopt=reposdir=/etc/yum.repos.d --setopt=varsdir=/etc/dnf/vars,/etc/yum/vars \
        --setopt=module_platform_id=platform:el9 --setopt=install_weak_deps=False \
        --disablerepo='*' --enablerepo=epel "$@" \
        install --downloadonly --downloaddir="$bundle/rpms" "${packages[@]}"
}

download_rocky_packages() {
    local installroot=$1 repository=$2 snapshot=$3 tree repo
    shift 3
    local repos=("$@")
    for tree in BaseOS AppStream CRB; do
        repo=rocky-${tree,,}
        repos+=(
            --repofrompath="$repo,$repository/$tree/x86_64/$snapshot/"
            --enablerepo="$repo" --setopt="$repo.gpgcheck=True"
            --setopt="$repo.gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-Rocky-9"
        )
    done
    download_packages "$installroot" "${repos[@]}"
}

if [[ "$target" == 9.8 ]]; then
    rpm_options=(--define 'capture_rocky98 1')
    install -D -m 0644 linux/capture_report_install_only.py "$bundle/dnf-plugins/capture_report_install_only.py"
else
    rpm_options=()
fi
rpm_options+=(--define "dist .el9_${target#9.}" --define "capture_version $capture_version")

if [[ -n "$source_rpm" ]]; then
    previous_app=./usr/share/ablestack/capture-report
    install -d "$work/previous"
    rpm2cpio "$source_rpm" | (
        cd "$work/previous"
        cpio -id --quiet --no-absolute-filenames "$previous_app/rpms/*.rpm" "$previous_app/rocky-target"
    )
    if [[ "$(<"$work/previous/$previous_app/rocky-target")" != "$target" ]]; then
        echo '기존 RPM의 빌드 대상이 이번 빌드와 다릅니다.' >&2
        exit 1
    fi
    cp -- "$work/previous/$previous_app/rpms/"*.rpm "$bundle/rpms/"
    rm -f -- "$bundle/rpms/"{chromium,chromedriver}-*.rpm
elif [[ "$target" == 9.8 ]]; then
    vault=https://download.rockylinux.org/vault/rocky/9.8
    # Keep dependencies from the original 9.8 media and the final 9.8 update snapshot.
    for snapshot in kickstart os; do
        download_rocky_packages "$work/installroot-$snapshot" "$vault" "$snapshot" \
            --nobest --setopt='epel.excludepkgs=*.el9_9*'
    done
else
    download_rocky_packages "$work/installroot" https://download.rockylinux.org/pub/rocky/9.9 os
fi

cp -- /etc/pki/rpm-gpg/RPM-GPG-KEY-{Rocky-9,EPEL-9} "$bundle/keys/"
install -d "$work/keyroot"
rpm --root "$work/keyroot" --import "$bundle/keys/"*
rpmkeys --root "$work/keyroot" --checksig "$bundle/rpms/"*.rpm
rpm --root "$work/keyroot" -qp \
    --qf '%{NAME}\t%{VERSION}-%{RELEASE}\t%{ARCH}\t%{SOURCERPM}\t%{LICENSE}\n' \
    "$bundle/rpms/"*.rpm | LC_ALL=C sort > "$bundle/rpm-manifest.tsv"
if [[ "$target" == 9.8 ]] && grep -E '\.el9_9' "$bundle/rpm-manifest.tsv"; then
    echo 'Rocky Linux 9.9 RPM이 9.8 설치 파일에 포함되었습니다.' >&2
    exit 1
fi
createrepo_c "$bundle/rpms"

tar -C "$bundle" -cf "$rpmbuild_dir/SOURCES/capture-report-payload.tar" .
rpmbuild -bb --define "_topdir $rpmbuild_dir" "${rpm_options[@]}" linux/ablestack-capture-report.spec
packages=("$rpmbuild_dir/RPMS/x86_64/"ablestack-capture-report-*.rpm)
if [[ ${#packages[@]} != 1 || ! -f ${packages[0]} ]]; then
    echo '빌드 결과에서 설치용 RPM 하나를 찾지 못했습니다.' >&2
    exit 1
fi
filename=${packages[0]##*/}
mv -f -- "${packages[0]}" "$output_dir/$filename"
(
    cd -- "$output_dir"
    sha256sum "$filename" > "$filename.sha256"
)
printf '설치 파일을 만들었습니다. %s\n' "$output_dir/$filename"
