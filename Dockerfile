ARG AMSFORGE_TOOLCHAIN_IMAGE=localhost/amsforge-toolchain:m41
FROM ${AMSFORGE_TOOLCHAIN_IMAGE}

ARG AMSFORGE_REVISION="unresolved: no source revision supplied"
ARG AMSFORGE_SOURCE_DIRTY_STATE="unresolved: build input state not supplied"
ENV AMSFORGE_HOME=/opt/amsforge \
    AMSFORGE_WORKSPACE=/workspace \
    AMSFORGE_ARTIFACTS=/artifacts \
    AMSFORGE_RUNTIME_PROFILE=amsforge-dev \
    AMSFORGE_REVISION=${AMSFORGE_REVISION} \
    AMSFORGE_SOURCE_DIRTY_STATE=${AMSFORGE_SOURCE_DIRTY_STATE}

USER root
RUN mkdir -p "${AMSFORGE_WORKSPACE}" "${AMSFORGE_ARTIFACTS}" \
    && chown -R 1000:1000 "${AMSFORGE_HOME}" "${AMSFORGE_WORKSPACE}" "${AMSFORGE_ARTIFACTS}"

COPY --chown=1000:1000 . ${AMSFORGE_HOME}/source
RUN python3 /opt/amsforge/toolchain.py verify-record --root /opt/amsforge --lock "${AMSFORGE_HOME}/source/docker/toolchain.lock.json" --record /opt/amsforge/toolchain-record.json
RUN test "$(python3 /opt/amsforge/toolchain.py input-digest --context "${AMSFORGE_HOME}/source")" = "$(cat /opt/amsforge/toolchain/input-sha256.txt)"
RUN python3 -m venv "${AMSFORGE_HOME}/venv" \
    && "${AMSFORGE_HOME}/venv/bin/python" -m pip install --no-cache-dir -r "${AMSFORGE_HOME}/source/requirements.lock" \
    && "${AMSFORGE_HOME}/venv/bin/python" -m pip install --no-cache-dir "${AMSFORGE_HOME}/source" --no-deps --no-build-isolation
RUN python3 "${AMSFORGE_HOME}/source/docker/context-digest.py" "${AMSFORGE_HOME}/source" > "${AMSFORGE_HOME}/context.sha256"
COPY --chmod=0755 docker/amsforge-entrypoint.sh /usr/local/bin/amsforge

USER 1000:1000
WORKDIR ${AMSFORGE_WORKSPACE}

ENTRYPOINT ["amsforge"]
CMD ["--help"]
