#!/bin/bash
set -eu
cd /workspace/{workdir}
git apply --whitespace=nowarn /solution/fix.patch
