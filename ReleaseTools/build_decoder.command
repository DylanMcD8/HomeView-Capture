#!/bin/zsh
set -euo pipefail
cd "${0:A:h}/.."
archive="$PWD/ReleaseSources/ffmpeg-7.0.3.tar.xz"
mkdir -p ReleaseSources Build/Release
if [[ ! -f "$archive" ]]; then
  curl --fail --location https://ffmpeg.org/releases/ffmpeg-7.0.3.tar.xz -o "$archive"
fi
print 'bbb18f3cc5c1c34b21cf176c0168c4d9aa97697542a97f60d491a58a814dea65  '"$archive" | shasum -a 256 -c -
if [[ ! -f Build/Release/ffmpeg-7.0.3/configure ]]; then tar -xf "$archive" -C Build/Release; fi
cd Build/Release/ffmpeg-7.0.3
./configure --prefix="$PWD/install" --disable-autodetect --disable-everything --disable-network --disable-shared --enable-static --disable-doc --disable-debug --disable-ffplay --disable-ffprobe --enable-ffmpeg --enable-protocol=file,pipe --enable-demuxer=h264,hevc --enable-parser=h264,hevc --enable-decoder=h264,hevc --enable-encoder=png --enable-muxer=image2pipe --enable-filter=select,scale,format,null --enable-zlib --cc=clang --extra-cflags=-mmacosx-version-min=14.0 --extra-ldflags=-mmacosx-version-min=14.0
make -j "${HOMEVIEW_BUILD_JOBS:-6}"
make install
