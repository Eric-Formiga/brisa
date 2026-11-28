import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // O contrato é publicado como código-fonte TypeScript (workspace npm).
  transpilePackages: ["@chat/contract"],
};

export default nextConfig;
