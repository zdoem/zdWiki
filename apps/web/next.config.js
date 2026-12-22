/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Metadata is static. Render it in <head> so React won't claim a
  // translator's prepended tooltip as the streaming metadata <div>.
  htmlLimitedBots: /.*/,
  output: 'standalone',
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: 'http://127.0.0.1:8000/api/:path*',
      },
      { source: '/auth/:path*', destination: 'http://127.0.0.1:8000/auth/:path*' },
    ];
  },
};

module.exports = nextConfig;
