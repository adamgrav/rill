{ pkgs }:
let
  darwin = pkgs.stdenv.hostPlatform.isDarwin;
  target = if darwin then "macos-arm64" else "linux-x86_64";
in
pkgs.stdenvNoCC.mkDerivation rec {
  pname = "blood";
  version = "0.0.25";
  src = pkgs.fetchurl {
    url = "https://github.com/anomalyco/blood/releases/download/v${version}/blood-${version}-${target}.tar.gz";
    sha256 =
      if darwin then
        "d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566"
      else
        "0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84";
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
