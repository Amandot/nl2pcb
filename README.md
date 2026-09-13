This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Project Structure

```text
.
├── .dvc/
├── .dvcignore
├── .git/
├── .gitignore
├── .next/
├── AGENTS.md
├── backend/
│   ├── data/
│   ├── jobs/
│   ├── templates/
│   ├── export_service.py
│   ├── main.py
│   ├── models.py
│   ├── nlp_parser.py
│   ├── optimization_service.py
│   ├── orchestration_service.py
│   ├── projects_service.py
│   ├── requirements.txt
│   ├── synthesis.py
│   ├── test_ato.ato
│   ├── test_orchestration.py
│   └── test_synthesis.py
├── checkpoints/
│   ├── cnn_calibration_log.json
│   ├── cnn_metadata.json
│   ├── cnn_surrogate.pt
│   ├── gnn_metadata.json
│   └── gnn_placement.pt
├── checkpoints.dvc
├── CLAUDE.md
├── components.json
├── context/
│   ├── architecture.md
│   └── progress-tracker.md
├── data/
│   ├── circuits/
│   ├── placements/
│   ├── rendered/
│   └── simulation/
├── dvc.lock
├── dvc.yaml
├── dvc_storage/
│   └── files/
├── eslint.config.mjs
├── jobs/
├── next-env.d.ts
├── next.config.ts
├── node_modules/
├── package-lock.json
├── package.json
├── pipeline/
│   ├── __init__.py
│   ├── params.yaml
│   ├── cnn/
│   ├── generators/
│   ├── gnn/
│   ├── optimization/
│   ├── rendering/
│   ├── simulation/
│   └── topologies/
├── postcss.config.mjs
├── public/
├── README.md
├── run_pipeline.py
├── src/
│   ├── app/
│   ├── components/
│   └── lib/
├── tsconfig.json
├── tsconfig.tsbuildinfo
└── ...
```

This project combines a Next.js frontend, a Python-based backend and ML pipeline, circuit datasets, model checkpoints, and generated placement/rendering artifacts.

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.
