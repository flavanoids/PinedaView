# SPDX-License-Identifier: Apache-2.0
"""Antigua's recipe box: favorites, history and showing one on screen."""

from __future__ import annotations

import logging

from fastapi import (
    APIRouter,
)

from pinedaview.recipes import RecipeBox, RecipeFavorite, RecipeShown
from pinedaview.routes.deps import RuntimeDep, antigua

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/recipes")
async def recipe_box(runtime: RuntimeDep) -> RecipeBox:
    """Antigua's favorite recipes and recipe history."""
    # Favorites and history, each recipe whole, with its page's URL.
    return RecipeBox.model_validate(await antigua(runtime, "GET", "/recipes"))


@router.post("/api/recipes/{recipe_id}/favorite")
async def favorite_recipe(recipe_id: str, runtime: RuntimeDep) -> RecipeFavorite:
    """Add a recipe to the favorites."""
    row = await antigua(runtime, "POST", f"/recipes/{recipe_id}/favorite")
    return RecipeFavorite.model_validate(row)


@router.delete("/api/recipes/{recipe_id}/favorite")
async def unfavorite_recipe(recipe_id: str, runtime: RuntimeDep) -> RecipeFavorite:
    """Remove a recipe from the favorites."""
    row = await antigua(runtime, "DELETE", f"/recipes/{recipe_id}/favorite")
    return RecipeFavorite.model_validate(row)


@router.post("/api/recipes/{recipe_id}/show")
async def show_recipe(recipe_id: str, runtime: RuntimeDep) -> RecipeShown:
    """Show a recipe on screen."""
    # Antigua opens it and puts its card up, ready for "Alexa, I'm ready".
    return RecipeShown.model_validate(await antigua(runtime, "POST", f"/recipes/{recipe_id}/show"))
