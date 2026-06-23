# SepticFlow Pro

Complete Next.js 15 SaaS application for septic tank pumping and portable toilet rental businesses.

## Features

- **Landing Page** - Stunning, mobile-first marketing page with animations
- **Dashboard** - Real-time analytics, scheduling, and KPI tracking
- **Contacts** - Full CRM with import/export, filtering, and status tracking
- **Campaigns** - Bulk email with anti-spam protection, templates, and scheduling
- **Analytics** - Open rates, reply rates, bounce tracking, and performance charts
- **Settings** - SMTP configuration, notifications, security, and billing

## Tech Stack

- **Framework**: Next.js 15 (App Router)
- **Language**: TypeScript
- **Styling**: Tailwind CSS + shadcn/ui components
- **Database**: PostgreSQL + Prisma ORM
- **Auth**: NextAuth.js
- **Animation**: Framer Motion
- **Icons**: Lucide React

## Quick Start

```bash
# 1. Install dependencies
npm install

# 2. Setup environment
cp .env.example .env
# Edit .env with your credentials

# 3. Setup database
npx prisma db push
npx prisma generate

# 4. Run development server
npm run dev
```

Open [http://localhost:3000](http://localhost:3000)

## Deployment

### Vercel (Recommended)
```bash
npm i -g vercel
vercel --prod
```

### Docker
```bash
docker build -t septicflow .
docker run -p 3000:3000 septicflow
```

## Project Structure

```
src/
  app/
    (landing)/          # Marketing pages
      page/             # Landing page
    (dashboard)/        # App pages
      dashboard/        # Main dashboard
      contacts/         # CRM
      campaigns/        # Email campaigns
      analytics/        # Performance analytics
      settings/         # Account settings
    api/                # API routes
  components/
    landing/            # Landing page components
    dashboard/          # Dashboard components
    ui/                 # Reusable UI components
  lib/
    db.ts               # Prisma client
    auth.ts             # NextAuth config
    email.ts            # Email service
    utils.ts            # Utilities
  styles/
    globals.css           # Global styles
prisma/
  schema.prisma         # Database schema
```

## License

MIT
