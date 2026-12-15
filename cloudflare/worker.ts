import { Container, getContainer } from '@cloudflare/containers';

interface Env {
  APP: DurableObjectNamespace<InvoiceApp>;
  DATABASE_URL: string;
  SECRET_KEY: string;
  ADMIN_PASSWORD: string;
}

export class InvoiceApp extends Container<Env> {
  defaultPort = 8080;
  sleepAfter = '10m';
  envVars = {
    FLASK_CONFIG: 'production',
    DATABASE_URL: this.env.DATABASE_URL,
    SECRET_KEY: this.env.SECRET_KEY,
    ADMIN_PASSWORD: this.env.ADMIN_PASSWORD,
  };
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    if (url.protocol !== 'https:' && url.hostname !== 'localhost' && url.hostname !== '127.0.0.1') {
      url.protocol = 'https:';
      return Response.redirect(url.toString(), 308);
    }
    const headers = new Headers(request.headers);
    headers.delete('Forwarded');
    headers.set('X-Forwarded-Proto', url.protocol.slice(0, -1));
    headers.set('X-Forwarded-Host', url.host);
    headers.set('X-Forwarded-For', request.headers.get('CF-Connecting-IP') || '127.0.0.1');
    try {
      return await getContainer(env.APP, 'invoiceapp').fetch(new Request(request, { headers }));
    } catch {
      return new Response('Service temporairement indisponible. Veuillez réessayer.', {
        status: 503,
        headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' },
      });
    }
  },
};
