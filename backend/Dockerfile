FROM astral/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM public.ecr.aws/lambda/python:3.14@sha256:ac9733382b5be786342d4b61733b9ffac44c1d8868158137052ac542b20437f7
#checkov:skip=CKV_DOCKER_2:It only runs checks on a developer's machine
#checkov:skip=CKV_DOCKER_3:It only runs checks on a developer's machine
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /evergreen/backend
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project
ENTRYPOINT []
