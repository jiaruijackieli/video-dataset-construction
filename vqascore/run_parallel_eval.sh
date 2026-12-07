#!/bin/bash

# Set up cache directories with fallback if SCRATCH is not defined
if [[ -z "$SCRATCH" ]]; then
    SCRATCH="$(pwd)/scratch"
    echo "[Info] SCRATCH not defined, using fallback: $SCRATCH"
    mkdir -p "$SCRATCH"
fi

export HF_HOME=$SCRATCH/hf_cache
export TRANSFORMERS_CACHE=$HF_HOME/transformers
export HF_HUB_CACHE=$HF_HOME/hub
export HF_DATASETS_CACHE=$HF_HOME/datasets

export TRITON_CACHE_DIR=$SCRATCH/triton_cache

export HF_HUB_ENABLE_HF_TRANSFER=1

# Ensure cache directories exist and are writable
mkdir -p "$HF_HOME" "$TRANSFORMERS_CACHE" "$HF_HUB_CACHE" "$HF_DATASETS_CACHE" "$TRITON_CACHE_DIR"

# Simple Parallel GPU Evaluation Orchestrator
# Usage: ./run_parallel_eval.sh input.json ref.json [num_gpus_or_gpu_list]

set -e

# Script arguments
INPUT_FILE="$1"
REF_FILE="$2"
GPU_SPEC="${3:-}"

if [[ -z "$INPUT_FILE" ]] || [[ -z "$REF_FILE" ]]; then
    echo "Usage: $0 input.json ref.json [num_gpus_or_gpu_list]"
    echo "  input.json           - Input JSON file with video/label pairs"
    echo "  ref.json             - Reference JSON file with question templates"
    echo "  num_gpus_or_gpu_list - Number of GPUs (e.g., 4) or comma-separated GPU IDs (e.g., 1,2,3,4)"
    exit 1
fi

if [[ ! -f "$INPUT_FILE" ]]; then
    echo "Error: Input file '$INPUT_FILE' not found"
    exit 1
fi

if [[ ! -f "$REF_FILE" ]]; then
    echo "Error: Reference file '$REF_FILE' not found"
    exit 1
fi

if [[ ! -f "file_management.py" ]]; then
    echo "Error: file_management.py not found"
    exit 1
fi

if [[ ! -f "score.py" ]]; then
    echo "Error: score.py not found"
    exit 1
fi

GPU_LIST=()
if [[ -z "$GPU_SPEC" ]]; then
    # Auto-detect number of GPUs if not specified
    if command -v nvidia-smi &> /dev/null; then
        NUM_GPUS=$(nvidia-smi --list-gpus | wc -l)
        echo "[Info] Auto-detected $NUM_GPUS GPUs"
        for ((i=0; i<NUM_GPUS; i++)); do
            GPU_LIST+=($i)
        done
    else
        echo "Error: nvidia-smi not found and gpu specification not provided"
        exit 1
    fi
elif [[ "$GPU_SPEC" =~ ^[0-9]+$ ]]; then
    # Numeric specification (number of GPUs starting from 0)
    NUM_GPUS="$GPU_SPEC"
    for ((i=0; i<NUM_GPUS; i++)); do
        GPU_LIST+=($i)
    done
elif [[ "$GPU_SPEC" =~ ^[0-9,]+$ ]]; then
    # Comma-separated GPU IDs
    IFS=',' read -ra GPU_LIST <<< "$GPU_SPEC"
    NUM_GPUS=${#GPU_LIST[@]}
else
    echo "Error: Invalid GPU specification '$GPU_SPEC'"
    echo "Use either a number (e.g., 4) or comma-separated GPU IDs (e.g., 1,2,3,4)"
    exit 1
fi

if [[ $NUM_GPUS -eq 0 ]]; then
    echo "Error: No GPUs specified"
    exit 1
fi

echo "[Info] Using ${GPU_LIST[*]} GPUs for parallel evaluation"
echo "[Info] Input file: $INPUT_FILE"
echo "[Info] Reference file: $REF_FILE"

BASE_NAME=$(basename "$INPUT_FILE" .json)
BASE_DIR=$(dirname "$INPUT_FILE")

# Create local video directory based on JSON filename
VIDEO_DIR="$BASE_DIR/$BASE_NAME"
echo "[Info] Video directory: $VIDEO_DIR"

echo "[Info] Downloading videos from Hugging Face dataset..."
if ! command -v hf &> /dev/null; then
    echo "Error: Hugging Face CLI (hf) not found. Please install with: pip install huggingface_hub[cli]"
    exit 1
fi

# Download to temporary directory to avoid nested structure
TEMP_DOWNLOAD_DIR="$BASE_DIR/temp_${BASE_NAME}_download"
mkdir -p "$TEMP_DOWNLOAD_DIR"

hf download jackieyayqli/vqascore \
  --repo-type dataset \
  --include "random/${BASE_NAME}/*" \
  --local-dir "$TEMP_DOWNLOAD_DIR"

if [[ $? -ne 0 ]]; then
    echo "Error: Video download failed"
    exit 1
fi

# Move videos from nested structure to flat structure
mkdir -p "$VIDEO_DIR"
if [[ -d "$TEMP_DOWNLOAD_DIR/random/${BASE_NAME}" ]]; then
    echo "[Info] Moving videos to flat directory structure..."
    mv "$TEMP_DOWNLOAD_DIR/random/${BASE_NAME}"/* "$VIDEO_DIR"/ 2>/dev/null || true
    echo "[Info] Cleaning up temporary download directory..."
    rm -rf "$TEMP_DOWNLOAD_DIR"
else
    echo "Error: Expected directory structure not found in download"
    echo "Contents of temp directory:"
    find "$TEMP_DOWNLOAD_DIR" -type f | head -10
    exit 1
fi

echo "[Info] Videos downloaded successfully to: $VIDEO_DIR"

# Create local JSON file with updated video paths
echo "[Info] Creating local JSON file with updated video paths..."
python3 file_management.py create_local_json --input_file "$INPUT_FILE" --video_dir "$VIDEO_DIR"

if [[ $? -ne 0 ]]; then
    echo "Error: Failed to create local JSON file"
    exit 1
fi

# Construct the local JSON filename
LOCAL_JSON_FILE="${BASE_DIR}/${BASE_NAME}_local.json"
if [[ ! -f "$LOCAL_JSON_FILE" ]]; then
    echo "Error: Local JSON file '$LOCAL_JSON_FILE' not found after creation"
    exit 1
fi

echo "[Info] Using local JSON file: $LOCAL_JSON_FILE"

TEMP_DIR="$BASE_DIR/${BASE_NAME}_chunks"
mkdir -p "$TEMP_DIR"

echo "[Info] Creating data chunks in: $TEMP_DIR"

# Split input file into chunks using file_management.py (now using local JSON)
python3 file_management.py split --input_file "$LOCAL_JSON_FILE" --num_gpus "$NUM_GPUS" --output_dir "$TEMP_DIR"

echo "[Info] Starting evaluation processes..."
PIDS=()
OUTPUT_FILES=()

for ((i=0; i<${#GPU_LIST[@]}; i++)); do
    gpu_id=${GPU_LIST[$i]}
    CHUNK_FILE="$TEMP_DIR/chunk_${i}.json"
    
    if [[ -f "$CHUNK_FILE" ]]; then
        LOG_FILE="$TEMP_DIR/gpu_${gpu_id}.log"
        OUTPUT_FILE="${CHUNK_FILE%.json}_scored.json"
        OUTPUT_FILES+=("$OUTPUT_FILE")
        
        echo "[Info] Starting GPU $gpu_id process..."
        
        # Run in background with GPU isolation and output redirect
        (
            export CUDA_VISIBLE_DEVICES=$gpu_id
            python3 score.py -i "$CHUNK_FILE" -r "$REF_FILE" > "$LOG_FILE" 2>&1
            echo "[GPU $gpu_id] Process completed" >> "$LOG_FILE"
        ) &
        
        PIDS+=($!)
        echo "[Info] GPU $gpu_id process started (PID: ${PIDS[-1]}) - logs: gpu_${gpu_id}.log"
    else
        echo "[Info] No chunk file for GPU index $i (GPU ID $gpu_id), skipping"
    fi
done

echo "[Info] Waiting for all GPU processes to complete..."
echo "[Info] Monitor progress with: tail -f $TEMP_DIR/gpu_*.log"

for i in "${!PIDS[@]}"; do
    wait "${PIDS[$i]}"
    exit_code=$?
    gpu_id=${GPU_LIST[$i]}
    if [[ $exit_code -ne 0 ]]; then
        echo "[Warning] GPU $gpu_id process failed with exit code $exit_code"
        echo "[Warning] Check log: $TEMP_DIR/gpu_${gpu_id}.log"
    else
        echo "[Info] GPU $gpu_id process completed successfully"
    fi
done

echo "[Info] All GPU processes completed"

# Merge results using file_management.py
FINAL_OUTPUT="${BASE_DIR}/${BASE_NAME}_scored.json"
echo "[Info] Merging results into: $FINAL_OUTPUT"

python3 file_management.py merge --output_files "${OUTPUT_FILES[@]}" --final_output "$FINAL_OUTPUT" --original_file "$INPUT_FILE"

# Cleanup temporary files
echo "[Info] Cleaning up chunk files..."
rm -f "$TEMP_DIR"/chunk_*.json

echo ""
echo "[Done] Parallel evaluation completed!"
echo "[Done] Results written to: $FINAL_OUTPUT"
echo "[Done] Videos downloaded to: $VIDEO_DIR"
echo "[Done] Logs available in: $TEMP_DIR/gpu_*.log"
echo "[Done] Used GPUs: ${GPU_LIST[*]}"