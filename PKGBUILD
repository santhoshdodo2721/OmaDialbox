pkgname=omarchy-configurator
pkgver=0.6.24
pkgrel=1
pkgdesc='Review and recover Omarchy desktop changes'
arch=('any')
depends=('python' 'pyside6' 'qt6-imageformats' 'ffmpeg')
makedepends=('python')
options=('!debug')

package() {
    local site
    site="$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
    install -Dm644 -t "$pkgdir$site/omarchy_configurator" "$startdir"/omarchy_configurator/*.py
    install -Dm755 "$startdir/packaging/omarchy-configurator" "$pkgdir/usr/bin/omarchy-configurator"
    ln -s omarchy-configurator "$pkgdir/usr/bin/OmaDialbox"
    install -Dm644 -t "$pkgdir/usr/share/applications" "$startdir/packaging/omarchy-configurator.desktop"
}
