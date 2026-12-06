import { useCafeMenu } from "../state/useCafeMenu";

export function OwnerPortal() {
  const { menu, error, toggleSoldOut } = useCafeMenu("two-shots");

  return (
    <section className="page-shell" data-testid="owner-portal">
      <header className="board-toolbar">
        <div>
          <h1>Owner Portal — {menu?.cafe.name ?? "Two Shots Espresso"}</h1>
          <p className="subtitle">
            Manage daily availability and menu pricing. Changes sync immediately to mobile ordering.
          </p>
        </div>
      </header>

      {error && <div className="alert alert--error">{error}</div>}

      <div className="portal-table-wrap">
        <table className="portal-table" data-testid="menu-admin-table">
          <thead>
            <tr>
              <th>Item</th>
              <th>Category</th>
              <th>Price</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {menu?.items.map((item) => (
              <tr key={item.id} data-testid={`portal-item-${item.id}`}>
                <td>
                  <strong>{item.name}</strong>
                  <div className="cell-sub">{item.description}</div>
                </td>
                <td>{item.category}</td>
                <td>{item.price_formatted}</td>
                <td>
                  <span
                    className={
                      item.is_available
                        ? "status-badge status-badge--ready"
                        : "status-badge status-badge--soldout"
                    }
                  >
                    {item.is_available ? "Available" : "Sold out"}
                  </span>
                </td>
                <td>
                  <button
                    type="button"
                    className={item.is_available ? "btn btn--outline" : "btn btn--primary"}
                    aria-label={`Toggle ${item.name} availability`}
                    onClick={() => void toggleSoldOut(item)}
                  >
                    {item.is_available ? "Mark sold out" : "Restock item"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
