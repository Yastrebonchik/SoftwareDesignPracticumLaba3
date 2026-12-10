FROM jenkins/jenkins:lts-jdk21
USER root
RUN apt-get update && apt-get install -y --no-install-recommends ansible-core maven openssh-client curl \
    && rm -rf /var/lib/apt/lists/*
USER jenkins
RUN jenkins-plugin-cli --plugins workflow-aggregator git junit credentials-binding pipeline-build-step
USER root
RUN curl -fsSL https://repo.maven.apache.org/maven2/io/qameta/allure/allure-commandline/2.34.1/allure-commandline-2.34.1.tgz \
    | tar xz -C /opt && ln -s /opt/allure-2.34.1/bin/allure /usr/local/bin/allure
USER jenkins
COPY init.groovy /usr/share/jenkins/ref/init.groovy.d/10-lab.groovy
