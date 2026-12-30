#!/usr/bin/env bash
# Run outside the checkout so source imports cannot mask packaging mistakes.
set -euo pipefail
root="$PWD"
dest=$(mktemp -d)
trap 'rm -rf "$dest"' EXIT
export PATH="$root/engine/target/release:$root/engine-upstream/target/release:$PATH"
if [[ ${1:-} == --blood ]]; then
    # Exercise a fetched dependency, including its explicit Process grant.
    cd "$dest"
    mkdir -p source/blood consumer
    cp -R "$root/blood/stateright" source/blood/
    git -C source init -q
    git -C source add blood/stateright
    git -C source -c user.name=Smoke -c user.email=smoke@example.org commit -qm "Test package"
    rev=$(git -C source rev-parse HEAD)
    cp "$root/blood/examples/channel.blood" consumer/
    cd consumer
    cat > package.blood <<BLOOD
Package {
    name: "examples"
    deps: [
        Dep { name: "verify", source: .Blood }
        Dep {
            name: "stateright", caps: [.Process]
            source: .Git { url: "file://$dest/source", path: "blood/stateright", rev: "$rev" }
        }
    ]
}
BLOOD
    export BLOOD_PKG_ALLOW_LOCAL=1
    blood pkg lock
    blood build --frozen examples.channel.main -o channel
    ./channel stateright-tl Terminal 4 0 | grep -x 'stateright-tl 9 13 4'
    exit 0
fi
make -C c install PREFIX="$dest/native"
make -C cpp install PREFIX="$dest/cxx"
python3 -m pip install --disable-pip-version-check --target "$dest/py" ./python
npm pack ./javascript --pack-destination "$dest" --silent
cd "$dest"
npm install --no-audit --no-fund --ignore-scripts ./*.tgz
cp "$root/javascript/channel.js" channel.mjs
node channel.mjs stateright
cp "$root/python/channel.py" .
PYTHONPATH="$dest/py" python3 channel.py stateright-tl
cc -std=c11 -Inative/include "$root/c/channel.c" -Lnative/lib -lstateright -ljson-c -o example-c
c++ -std=c++17 -Icxx/include "$root/cpp/channel.cpp" -Lcxx/lib -lstateright -ljson-c -o example-cpp
./example-c stateright
./example-cpp stateright-tl
go mod init example.org/smoke
go mod edit -replace "github.com/ANRGUSC/stateright-frontends/go=$root/go"
cp "$root/go/examples/retry/main.go" .
go mod tidy
go run .
# Resolve the exact versioned JAR and its transitive dependencies as a consumer.
# The repository starts empty by default. CI sets SMOKE_MAVEN_REPO to reuse cached
# third-party downloads. Our own artifact is removed first either way, so it can
# only come from the JAR and POM installed below.
version=$(cat "$root/VERSION")
repo="${SMOKE_MAVEN_REPO:-$dest/maven-repository}"
rm -rf "$repo/org/anrgusc/stateright"
jar="$root/java/target/stateright-$version.jar"
mvn --batch-mode -Dmaven.repo.local="$repo" \
    org.apache.maven.plugins:maven-install-plugin:3.1.2:install-file \
    -Dfile="$jar" -DpomFile="$root/java/pom.xml"
cat > pom.xml <<EOF
<project>
  <modelVersion>4.0.0</modelVersion>
  <groupId>example.org</groupId><artifactId>smoke</artifactId><version>1</version>
  <dependencies>
    <dependency>
      <groupId>org.anrgusc</groupId><artifactId>stateright</artifactId><version>$version</version>
    </dependency>
  </dependencies>
</project>
EOF
mvn --batch-mode -Dmaven.repo.local="$repo" \
    org.apache.maven.plugins:maven-dependency-plugin:3.8.1:build-classpath \
    -Dmdep.outputFile="$dest/java-classpath"
classpath=$(cat "$dest/java-classpath")
installed="$repo/org/anrgusc/stateright/$version/stateright-$version.jar"
[[ ":$classpath:" == *":$installed:"* ]]
cmp "$jar" "$installed"
javac -cp "$classpath" -d . "$root/java/Channel.java"
java -cp ".:$classpath" Channel stateright
