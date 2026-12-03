"use client";

import { useParams } from "next/navigation";
import OrderingPage from "../page";

// Dynamic route rendering the ordering page for /<cafe-slug> URLs.
export default function CafeSlugPage() {
  const params = useParams();
  const cafeSlug = typeof params?.cafeSlug === "string" ? params.cafeSlug : "";
  return <OrderingPage initialSlug={cafeSlug} />;
}
