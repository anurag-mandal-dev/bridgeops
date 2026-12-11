#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -ne 1 ]]; then
  echo "Usage: deploy_lambda.sh LAMBDA_SOURCE_DIR" >&2
  exit 2
fi

: "${AWS_LAMBDA_FUNCTION_NAME:?AWS_LAMBDA_FUNCTION_NAME must be configured}"
: "${AWS_REGION:?AWS_REGION must be configured}"

source_dir="$1"
if [[ ! "$AWS_LAMBDA_FUNCTION_NAME" =~ ^[A-Za-z0-9_-]{1,64}$ ]]; then
  echo "AWS_LAMBDA_FUNCTION_NAME contains unsupported characters." >&2
  exit 2
fi
if [[ ! "$AWS_REGION" =~ ^[a-z]{2}(-gov)?-[a-z]+-[0-9]+$ ]]; then
  echo "AWS_REGION contains unsupported characters." >&2
  exit 2
fi
if [[ ! -f "${source_dir}/lambda_function.py" ]]; then
  echo "Lambda source directory must contain lambda_function.py." >&2
  exit 2
fi
if ! command -v zip >/dev/null 2>&1 || ! command -v aws >/dev/null 2>&1; then
  echo "The Jenkins agent requires both zip and AWS CLI v2." >&2
  exit 2
fi

temporary_directory="$(mktemp -d)"
trap 'rm -rf "$temporary_directory"' EXIT
package_path="${temporary_directory}/lambda.zip"
(
  cd "$source_dir"
  zip -q "$package_path" lambda_function.py
)

aws lambda update-function-code \
  --function-name "$AWS_LAMBDA_FUNCTION_NAME" \
  --zip-file "fileb://${package_path}" \
  --region "$AWS_REGION" >/dev/null

for attempt in $(seq 1 36); do
  update_status="$(aws lambda get-function-configuration \
    --function-name "$AWS_LAMBDA_FUNCTION_NAME" \
    --region "$AWS_REGION" \
    --query LastUpdateStatus \
    --output text)"
  case "$update_status" in
    Successful)
      printf 'FunctionName=%s\nLastUpdateStatus=%s\n' "$AWS_LAMBDA_FUNCTION_NAME" "$update_status"
      exit 0
      ;;
    Failed)
      echo "Lambda rejected the code update; inspect the function configuration in AWS." >&2
      exit 1
      ;;
    InProgress|None)
      sleep 5
      ;;
    *)
      echo "Unexpected Lambda update status: ${update_status}" >&2
      exit 1
      ;;
  esac
done

echo "Lambda code update did not finish within 180 seconds." >&2
exit 1
