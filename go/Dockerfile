# The multi-architecture Go toolchain image is pinned by manifest digest.
FROM --platform=$BUILDPLATFORM golang:1.27-bookworm@sha256:ce59b41415e2524ae99926fe1f37ce48ba8c194dcbd2a56a65436cdcefa2bd34 AS build
ARG TARGETOS
ARG TARGETARCH
WORKDIR /src
COPY go/go.mod ./go/go.mod
COPY go/cmd ./go/cmd
COPY go/internal ./go/internal
RUN cd go && CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -o /out/prento ./cmd/prento \
    && mkdir -p /out/results

FROM scratch AS runtime
COPY --from=build /out/prento /prento
COPY --from=build --chown=10001:10001 /out/results /results
USER 10001:10001
WORKDIR /results
ENTRYPOINT ["/prento"]
CMD ["--help"]
