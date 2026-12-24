FROM docker.io/library/ubuntu:noble-20241015@sha256:278628f08d4979fb9af9ead44277dbc9c92c2465922310916ad0c46ec9999295 AS builder

# Bootstrap TLS from one hash-checked package, retaining apt signature checks.
ADD https://snapshot.ubuntu.com/ubuntu/20250115T000000Z/pool/main/c/ca-certificates/ca-certificates_20240203_all.deb /tmp/ca-certificates.deb
RUN echo '641de77d8f142cfd62a1a6f964ba67b20754d3337c480efb529d086075a06c9a  /tmp/ca-certificates.deb' | sha256sum -c - \
    && dpkg-deb -x /tmp/ca-certificates.deb /tmp/ca-bootstrap \
    && mkdir -p /etc/ssl/certs \
    && cat /tmp/ca-bootstrap/usr/share/ca-certificates/mozilla/*.crt > /etc/ssl/certs/ca-certificates.crt \
    && rm -rf /tmp/ca-bootstrap /tmp/ca-certificates.deb
COPY docker/toolchain/setup-snapshot.sh docker/toolchain/install-packages.py /tmp/amsforge-inputs/docker/toolchain/
COPY docker/toolchain.py docker/toolchain.lock.json /tmp/amsforge-inputs/docker/
RUN sh /tmp/amsforge-inputs/docker/toolchain/setup-snapshot.sh \
    && python3 /tmp/amsforge-inputs/docker/toolchain/install-packages.py build \
    && rm -rf /var/lib/apt/lists/*
ENV SOURCE_DATE_EPOCH=1736899200
COPY docker/toolchain/build-openvaf.sh docker/toolchain/openvaf-clang.patch docker/toolchain/openvaf-gvn-call-equality.patch docker/toolchain/openvaf-idt-initial-condition.patch /tmp/amsforge-inputs/docker/toolchain/
RUN sh /tmp/amsforge-inputs/docker/toolchain/build-openvaf.sh
COPY docker/toolchain/build-ngspice-baseline.sh /tmp/amsforge-inputs/docker/toolchain/
RUN sh /tmp/amsforge-inputs/docker/toolchain/build-ngspice-baseline.sh
COPY docker/ngspice /tmp/amsforge-inputs/docker/ngspice
RUN sh /tmp/amsforge-inputs/docker/ngspice/build.sh /opt/amsforge/tools/ngspice-storage
COPY native/fst /tmp/amsforge-inputs/native/fst
COPY docker/toolchain/build-libfst.sh /tmp/amsforge-inputs/docker/toolchain/
RUN sh /tmp/amsforge-inputs/docker/toolchain/build-libfst.sh
COPY docker/toolchain /tmp/amsforge-inputs/docker/toolchain
RUN mkdir -p /opt/amsforge/toolchain \
    && python3 /tmp/amsforge-inputs/docker/toolchain.py input-digest --context /tmp/amsforge-inputs > /opt/amsforge/toolchain/input-sha256.txt \
    && dpkg-query -W -f='${Package}\t${Version}\n' > /opt/amsforge/toolchain/build-packages.txt

FROM docker.io/library/ubuntu:noble-20241015@sha256:278628f08d4979fb9af9ead44277dbc9c92c2465922310916ad0c46ec9999295 AS runtime
COPY --from=builder /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY docker/toolchain /tmp/amsforge-inputs/docker/toolchain
COPY docker/toolchain.py docker/toolchain.lock.json /tmp/amsforge-inputs/docker/
RUN sh /tmp/amsforge-inputs/docker/toolchain/setup-snapshot.sh \
    && python3 /tmp/amsforge-inputs/docker/toolchain/install-packages.py runtime \
    && rm -rf /var/lib/apt/lists/* /tmp/amsforge-inputs
COPY --from=builder /opt/amsforge/tools /opt/amsforge/tools
COPY --from=builder /opt/amsforge/toolchain /opt/amsforge/toolchain
COPY docker/toolchain.py docker/toolchain.lock.json /opt/amsforge/
COPY docker/ngspice/source.json /opt/amsforge/toolchain/ngspice-source.json
RUN dpkg-query -W -f='${Package}\t${Version}\n' > /opt/amsforge/toolchain/runtime-packages.txt \
    && python3 /opt/amsforge/toolchain.py record --root /opt/amsforge --lock /opt/amsforge/toolchain.lock.json --record /opt/amsforge/toolchain-record.json
ENV PATH=/opt/amsforge/tools/openvaf/bin:/opt/amsforge/tools/ngspice-baseline/bin:${PATH} \
    LD_LIBRARY_PATH=/opt/amsforge/tools/ngspice-storage/lib:/opt/amsforge/tools/ngspice-baseline/lib \
    AMSFORGE_BASE_IMAGE=docker.io/library/ubuntu:noble-20241015 \
    AMSFORGE_BASE_IMAGE_DIGEST=sha256:278628f08d4979fb9af9ead44277dbc9c92c2465922310916ad0c46ec9999295 \
    AMSFORGE_NGSPICE_BASELINE_LIBRARY=/opt/amsforge/tools/ngspice-baseline/lib/libngspice.so \
    AMSFORGE_NGSPICE_SHARED_LIBRARY=/opt/amsforge/tools/ngspice-storage/lib/libngspice.so \
    OMP_NUM_THREADS=1
ENV PATH=/opt/amsforge/tools/fst/bin:${PATH}
