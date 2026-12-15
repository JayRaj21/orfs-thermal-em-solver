# Custom ORFS image with ML dependencies (HotSpot thermal solver + Python packages).
#
# UNTESTED: this Dockerfile was changed (digest pin, pinned package versions) after the
# image openroad/orfs-ml:latest was built, and it has not been built since. The stored
# results were made with the existing image, whose facts are recorded below.
#
# Build, from the repository root (the build context must hold requirements-image.txt;
# .dockerignore keeps everything else out of it):
#   docker build -f docker/Dockerfile -t openroad/orfs-ml:latest .
#
# The tools in this repository call `docker run` on the image themselves (set OR_IMAGE
# to use another tag); there is no need to go through the ORFS util/docker_shell.
#
# The base image already contains OpenROAD, Yosys, KLayout, and all ORFS tooling.
# This layer adds:
#   - HotSpot (compact thermal solver, RC circuit model), built from the HEAD of its
#     repository at build time; the image used here has no recorded commit
#   - Python packages needed by the ML pipeline (versions in requirements-image.txt)
#
# Facts of the image used for the stored results (read from the local image):
#   image id    sha256:00d230bf111c2c241b925cf599999815e5b9297518e9d24be075294d3c321c9f
#   created     2026-08-10, on top of the base below plus the three layers here
#   base        openroad/orfs:latest, created 2026-05-29
#   hotspot     /usr/local/bin/hotspot, sha256 5ed0bb52b9d1af9a9858e188bb44bcf9f1927bf1878496ef82f268c4c13b4375
#               (the source tree was deleted in the build, so its commit is unknown;
#               the clone below is therefore NOT pinned)

FROM openroad/orfs@sha256:6431578e08ab2e80da445a16236f4301f9977d611153697be3432d923e12e85b

USER root

# ── System dependencies ────────────────────────────────────────────────────
# git/make/gcc: build HotSpot from source (not packaged in any distro)
# libblas-dev:  HotSpot links against BLAS for matrix ops in its thermal solver
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        gcc \
        make \
        libblas-dev \
    && rm -rf /var/lib/apt/lists/*

# ── HotSpot ──────────────────────────────────────────────────────────
# Clone, build, and install to /usr/local/bin so it's on PATH everywhere.
# --depth 1 fetches only the latest commit — faster, no history needed.
# We remove the source tree after installing to keep the image small.
# Not pinned: the commit of the stored image's HotSpot is unknown (see the header).
RUN git clone --depth 1 https://github.com/uvahotspot/HotSpot.git /tmp/hotspot \
    && cd /tmp/hotspot \
    && make \
    && cp hotspot /usr/local/bin/hotspot \
    && rm -rf /tmp/hotspot

# ── Python ML packages ─────────────────────────────────────────────────────
# The extraction scripts that run inside the container need numpy and scipy; the rest
# match what the stored image holds. torch-geometric is installed as plain
# torch-geometric (no torch-scatter or other extensions).
COPY requirements-image.txt /tmp/requirements-image.txt
RUN pip3 install --no-cache-dir -r /tmp/requirements-image.txt \
    && rm /tmp/requirements-image.txt

