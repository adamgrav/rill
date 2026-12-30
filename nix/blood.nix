{ pkgs }:
let
  darwin = pkgs.stdenv.hostPlatform.isDarwin;
  target = if darwin then "macos-arm64" else "linux-x86_64";
in
pkgs.stdenvNoCC.mkDerivation rec {
  pname = "blood";
  version = "0.0.28";
  src = pkgs.fetchurl {
    url = "https://github.com/anomalyco/blood/releases/download/v${version}/blood-${version}-${target}.tar.gz";
    sha256 =
      if darwin then
        "67037f4b13d6e8eacfd9f320dac2a02f9f6fe393263bed06d02ba281db2d9ee1"
      else
        "6722f48ec0407017595c0539682077132385607710f1657e3766884a6483365b";
  };
  sourceRoot = ".";
  dontConfigure = true;
  dontBuild = true;
  # The compiler verifies its own image against the shipped standard library.
  # On NixOS enable nix-ld so that the original Linux binary runs unchanged.
  dontFixup = true;
  installPhase = ''
    mkdir -p $out/libexec/blood $out/bin
    cp -R blood blood-dev std-store share LICENSE *NOTICES* UNICODE-LICENSE* $out/libexec/blood/
    ln -s ../libexec/blood/blood $out/bin/blood
    ln -s ../libexec/blood/blood-dev $out/bin/blood-dev
  '';
}
