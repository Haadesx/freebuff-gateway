#!/bin/bash
# ============================================================================
# FreeBuff Gateway — One-command setup script
# ============================================================================
# Installs the package, runs the setup wizard, and starts the gateway.
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/freebuff-gateway/main/setup.sh | bash
#   # Or run locally:
#   bash setup_freebuff.sh
# ============================================================================

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}"
echo "╔══════════════════════════════════════════════════════════╗"
echo "║          FreeBuff Gateway Setup                         ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo -e "${NC}"

# Check Python version
PYTHON=$(command -v python3 || command -v python)
if [ -z "$PYTHON" ]; then
    echo -e "${RED}Error: Python 3 is not installed${NC}"
    exit 1
fi

PYVER=$($PYTHON --version 2>&1 | grep -oP '\d+\.\d+' | head -1)
echo -e "${GREEN}✓${NC} Python $PYVER found"

# Install package
echo ""
echo -e "${BLUE}Installing FreeBuff Gateway...${NC}"
pip install freebuff-gateway 2>/dev/null || {
    echo -e "${YELLOW}Installing from source...${NC}"
    $PYTHON -m pip install --upgrade pip
    pip install -e .
}

echo ""
echo -e "${GREEN}✓${NC} FreeBuff Gateway installed!"

# Run setup wizard
echo ""
echo -e "${BLUE}Running setup wizard...${NC}"
freebuff-gateway setup

# Done
echo ""
echo -e "${GREEN}Setup complete!${NC}"
echo ""
echo "Start the gateway:"
echo ""
echo "  freebuff-gateway start --port 8080"
echo ""
echo "Open dashboard:"
echo ""
echo "  http://localhost:8080/v1/dashboard"
echo ""
