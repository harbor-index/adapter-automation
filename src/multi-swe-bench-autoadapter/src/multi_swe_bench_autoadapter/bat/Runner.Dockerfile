FROM {image}
RUN rustup toolchain install 1.42.0 --profile minimal
ENV RUSTUP_TOOLCHAIN=1.42.0
