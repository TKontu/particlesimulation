#!/bin/sh
# Download the dam-break reference data into ./raw (gitignored) and verify SHA256SUMS.
# The sources grant no redistribution licence, so the files are not committed; see README.md.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$here/raw"
cd "$here/raw"
B=https://9449af45-2363-44f6-8b03-03b6b7c2aee5.usrfiles.com
curl -fsSL -o SPHERIC_Test2.zip "$B/archives/9449af_6ce73873d6d04315853e481c337dbfca.zip"
curl -fsSL -o lobovsky2014_arxiv1308.0115.pdf https://arxiv.org/pdf/1308.0115v1
unzip -oq SPHERIC_Test2.zip
sha256sum -c "$here/SHA256SUMS"
