FROM hashicorp/terraform:1.17.3@sha256:6d6999dfef9c3b8c2e2b34bd13cd8c5f856b17565933d505c62add4893891a0f AS terraform

FROM astral/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM amazon/aws-cli:2.44.6@sha256:e07188145126632ca45119edb68b75d58d1892d208eb5700b3ac669c1f0b5991
#checkov:skip=CKV_DOCKER_2:It only runs commands on a developer's machine
#checkov:skip=CKV_DOCKER_3:It only runs commands on a developer's machine
RUN yum install -y -q jq && yum clean all
COPY --from=terraform /bin/terraform /usr/local/bin/terraform
COPY --from=uv /uv /usr/local/bin/uv
RUN mkdir -p /cache/terraform
ENV TF_PLUGIN_CACHE_DIR=/cache/terraform UV_CACHE_DIR=/cache/uv UV_PYTHON_INSTALL_DIR=/cache/python UV_PROJECT_ENVIRONMENT=/tmp/venv UV_LINK_MODE=copy
WORKDIR /evergreen
ENTRYPOINT []
CMD ["bash"]
