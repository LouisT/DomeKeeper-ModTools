.DEFAULT_GOAL := help
# Resolve the shared scripts relative to this Makefile even when a mod includes it
TOOLS := $(dir $(lastword $(MAKEFILE_LIST)))tools

ifeq ($(OS),Windows_NT)
PYTHON ?= python
else
PYTHON ?= python3
endif

COUNT ?= 2
SMOKE ?= local
export MOD GAME_PROJECT GAME_PCK COUNT SMOKE MOD_ARGS STEAM_LOGIN CHANGE_NOTE NAMESPACE APPLY

.PHONY: help setup template test package sync preview online smoke prepare publish workshop-tags

help:
	@echo Select a checkout with MOD=DomeKeeper-Tethered. A sole mod is selected automatically.
	@echo make setup    - Update the tools and prepare an imported game project from the Steam installation
	@echo make template MOD=DomeKeeper-newmod - Create an independent mod repository
	@echo make test     - Run standalone tests for the selected mod
	@echo make package  - Build the versioned ZIP in the selected dist/ folder
	@echo make sync     - Copy mod sources into GAME_PROJECT
	@echo make preview  - Play Relic Hunt solo with COUNT=1 or split-screen with COUNT=2, 3, or 4
	@echo make online   - Launch the selected mod through Steam
	@echo make smoke    - Run the selected game test with SMOKE=local or another scenario
	@echo make prepare  - Assemble the Steam Workshop upload locally
	@echo make workshop-tags - Preview manifest tags on an existing Steam item or use APPLY=1 to submit tags only
	@echo make publish  - Upload with STEAM_LOGIN and optional CHANGE_NOTE

setup:
	$(PYTHON) "$(TOOLS)/toolchain.py"
	$(PYTHON) "$(TOOLS)/recovery.py"

template:
	$(PYTHON) "$(TOOLS)/template.py"

test:
	$(PYTHON) "$(TOOLS)/test.py"

package sync:
	$(PYTHON) "$(TOOLS)/mod.py" $@

preview: package
	$(PYTHON) "$(TOOLS)/smoke.py" preview

online:
	$(PYTHON) "$(TOOLS)/online.py"

smoke: package
	$(PYTHON) "$(TOOLS)/smoke.py"

prepare publish:
	$(PYTHON) "$(TOOLS)/release.py" $@

workshop-tags:
ifeq ($(APPLY),1)
	$(PYTHON) "$(TOOLS)/workshop_tags.py" --apply
else
	$(PYTHON) "$(TOOLS)/workshop_tags.py"
endif
