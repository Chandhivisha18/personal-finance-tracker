from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.dependencies import get_current_user
from app.models import Category, User
from app.schemas import CategoryCreate, CategoryResponse, CategoryUpdate

router = APIRouter(prefix="/api/categories", tags=["categories"])

DEFAULT_CATEGORIES = {
    "expense": [
        "Food and beverages", "Rent and accommodation", "Transportation", "Shopping",
        "Healthcare", "Education", "Entertainment", "Utilities", "Subscriptions",
        "Personal care", "Travel", "Miscellaneous",
    ],
    "income": [
        "Salary", "Freelancing", "Business income", "Interest", "Gifts",
        "Refunds", "Other income",
    ],
}


def ensure_default_categories(db: Session, user_id: str) -> None:
    for category_type, names in DEFAULT_CATEGORIES.items():
        for name in names:
            exists = db.scalar(
                select(Category).where(
                    Category.user_id == user_id,
                    Category.name == name,
                    Category.category_type == category_type,
                )
            )
            if exists is None:
                db.add(Category(user_id=user_id, name=name, category_type=category_type))
    db.commit()


@router.get("", response_model=list[CategoryResponse])
def list_categories(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CategoryResponse]:
    ensure_default_categories(db, current_user.id)
    categories = db.scalars(
        select(Category).where(Category.user_id == current_user.id).order_by(Category.category_type, Category.name)
    ).all()
    return [CategoryResponse.model_validate(category) for category in categories]


@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CategoryResponse:
    existing = db.scalar(
        select(Category).where(
            Category.user_id == current_user.id,
            Category.name == payload.name,
            Category.category_type == payload.category_type,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Category already exists")
    if payload.parent_id:
        parent = db.scalar(
            select(Category).where(Category.id == payload.parent_id, Category.user_id == current_user.id)
        )
        if parent is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent category not found")
        if parent.category_type != payload.category_type:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Parent category type mismatch")
    category = Category(
        user_id=current_user.id,
        name=payload.name.strip(),
        category_type=payload.category_type,
        parent_id=payload.parent_id,
        icon=payload.icon,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return CategoryResponse.model_validate(category)


@router.patch("/{category_id}", response_model=CategoryResponse)
def update_category(
    category_id: str,
    payload: CategoryUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CategoryResponse:
    category = db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == current_user.id)
    )
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    if payload.parent_id:
        parent = db.scalar(
            select(Category).where(Category.id == payload.parent_id, Category.user_id == current_user.id)
        )
        if parent is None or parent.category_type != category.category_type:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid parent category")
    if payload.name is not None:
        category.name = payload.name.strip()
    if payload.parent_id is not None:
        category.parent_id = payload.parent_id
    if payload.icon is not None:
        category.icon = payload.icon
    if payload.is_active is not None:
        category.is_active = payload.is_active
    db.commit()
    db.refresh(category)
    return CategoryResponse.model_validate(category)
