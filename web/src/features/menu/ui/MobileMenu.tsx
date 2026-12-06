import { useEffect, useState } from "react";
import { PointsBadge, type LoyaltyStatus } from "@features/loyalty/api";
import { useCafeMenu } from "../state/useCafeMenu";

export function MobileMenu() {
  const { menu, error } = useCafeMenu("two-shots");
  const [loyalty, setLoyalty] = useState<LoyaltyStatus | null>(null);

  useEffect(() => {
    void fetch("/api/customers/1/loyalty")
      .then((res) => res.json())
      .then((data: LoyaltyStatus) => setLoyalty(data))
      .catch(() => {});
  }, []);

  return (
    <section className="mobile-frame" data-testid="mobile-menu">
      <div className="mobile-header">
        <div>
          <span className="mobile-kicker">Order Ahead</span>
          <h1>{menu?.cafe.name ?? "Two Shots Espresso"}</h1>
        </div>
        {loyalty && <PointsBadge points={loyalty.points} />}
      </div>

      {menu?.cafe.notice && <div className="cafe-notice">{menu.cafe.notice}</div>}
      {error && <div className="alert alert--error">{error}</div>}

      <div className="mobile-list">
        {menu?.items.map((item) => (
          <div
            key={item.id}
            className={item.is_available ? "menu-row" : "menu-row menu-row--soldout"}
            data-testid={`mobile-item-${item.name.toLowerCase().replace(/\s+/g, "-")}`}
          >
            <div>
              <div className="menu-row__title">
                <span>{item.name}</span>
                {!item.is_available && (
                  <span className="status-badge status-badge--soldout">Sold out</span>
                )}
              </div>
              <p className="menu-row__desc">{item.description}</p>
            </div>
            <div className="menu-row__action">
              <span className="menu-row__price">{item.price_formatted}</span>
              <button
                type="button"
                className="btn btn--primary"
                disabled={!item.is_available}
              >
                {item.is_available ? "Add" : "Unavailable"}
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
