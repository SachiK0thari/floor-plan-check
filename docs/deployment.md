# Deploying the public demo

The public demo is `plancheck/public_demo.py` in a container on Google Cloud Run. It shows three synthetic plans. It takes no uploads, stores nothing, calls no model and holds no secret.

The steps below have not been run yet. Update this file with anything that differs.

## What is deployed

- **Image:** `Dockerfile`. The checks run on the samples while the image is built, so a rule change that breaks them stops the build. `.dockerignore` admits only listed folders, so `.env`, `data/` and model weights cannot enter the image.
- **Service:** one container, 1 CPU, 512 MB, zero instances when idle and at most one when busy.
- **Identity:** its own service account with no permissions.

## First deployment

You need a Google Cloud project with a billing account, the [gcloud CLI](https://cloud.google.com/sdk/docs/install) and Docker. Project ids are public in image names, so pick one without personal details.

```sh
export PROJECT=your-project-id REGION=us-central1
export IMAGE=$REGION-docker.pkg.dev/$PROJECT/plancheck/demo:$(git rev-parse --short HEAD)

gcloud auth login
gcloud config set project $PROJECT
gcloud services enable run.googleapis.com artifactregistry.googleapis.com
gcloud artifacts repositories create plancheck --repository-format=docker --location=$REGION
gcloud iam service-accounts create plancheck-demo
gcloud auth configure-docker $REGION-docker.pkg.dev

make image
docker tag plancheck-demo $IMAGE
docker push $IMAGE

gcloud run deploy plancheck-demo --image $IMAGE --region $REGION \
  --service-account plancheck-demo@$PROJECT.iam.gserviceaccount.com \
  --allow-unauthenticated --cpu 1 --memory 512Mi --min-instances 0 --max-instances 1
```

The last command prints the address. Commit before building, so the image tag names the code in it.

## Check it

```sh
curl https://YOUR-ADDRESS/api/health
```

It answers `{"status": "ok", "samples": 3}`. Then open the page, pick each sample, run the checks and download a report.

## Later versions

Run the block from `make image` to `gcloud run deploy` again with a new `IMAGE`. To go back, send traffic to an earlier revision:

```sh
gcloud run revisions list --service plancheck-demo --region $REGION
gcloud run services update-traffic plancheck-demo --region $REGION --to-revisions REVISION=100
```

## Cost

The free tier was read on December 10, 2026: 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests a month for Cloud Run, and 0.5 GB of image storage. One image is about 160 MB compressed, so keep at most three. At portfolio traffic the expected cost is about zero.

The upper limit is not zero. If someone kept the one instance busy for a whole month, compute would cost roughly 60 US dollars, plus data transfer. Set a budget alert in the billing console. It sends an email and does not stop spending; to stop it, delete the service:

```sh
gcloud run services delete plancheck-demo --region $REGION
```

## Logs

Each line is JSON with a severity. An unexpected error shows the visitor only a short reference; search the logs for that reference to find the traceback.

```sh
gcloud run services logs read plancheck-demo --region $REGION --limit 50
```

## Left out on purpose

- **Uploads, accounts and a database:** they need the FastAPI service (D3), per-user storage and limits on model spending.
- **Live explanations:** the page shows saved ones the author has labelled, so a visitor cannot spend API credit.
- **Automatic deployment:** planned after the demo recording, from GitHub Actions with short-lived credentials instead of a stored key.
