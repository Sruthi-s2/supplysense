import { useEffect, useMemo, useState } from "react";

import { api, type POLineInput, type Product } from "@/api";

// The company's active products, for suggestions on order lines. Typing a product's name in a line's description
// (or picking it from the browser's suggestion list) fills in the unit and price and links the line to the product.
export function useCatalogue(alias: string, enabled: boolean) {
  const [products, setProducts] = useState<Product[]>([]);
  useEffect(() => {
    if (!enabled) return;
    api.products(alias).then(setProducts).catch(() => setProducts([]));  // suggestions are optional
  }, [alias, enabled]);

  const byName = useMemo(() => new Map(products.map((p) => [p.name.toLowerCase(), p])), [products]);

  function describe(line: POLineInput, description: string): POLineInput {
    const product = byName.get(description.trim().toLowerCase());
    if (product) {
      return { ...line, description, product_id: product.id, unit: product.unit, unit_price: String(Number(product.unit_price)) };
    }
    return { ...line, description, product_id: null };
  }

  return { products, describe };
}

export const CATALOGUE_LIST_ID = "catalogue-products";

export function CatalogueOptions({ products }: { products: Product[] }) {
  return (
    <datalist id={CATALOGUE_LIST_ID}>
      {products.map((p) => <option key={p.id} value={p.name}>{`${p.sku} · ${Number(p.unit_price).toFixed(2)} ${p.currency}`}</option>)}
    </datalist>
  );
}
