import type { NextConfig } from "next";

const development = process.env.NODE_ENV !== "production";
const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "Content-Security-Policy", value: [
          "default-src 'self'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
          "object-src 'none'", "img-src 'self' data:", "style-src 'self' 'unsafe-inline'",
          "script-src 'self' 'unsafe-inline'" + (development ? " 'unsafe-eval'" : ""),
          "connect-src 'self'",
        ].join("; ") },
      ],
    }];
  },
};
export default config;
