import React from "react";
import ComponentTypes from "@theme-original/NavbarItem/ComponentTypes";
import { CatalogLink } from "../../server";

function CatalogItem({ mobile }) {
  return (
    <CatalogLink
      className={
        mobile ? "menu__link" : "navbar__item navbar__link nav-catalog"
      }
    >
      Open catalog
    </CatalogLink>
  );
}

export default { ...ComponentTypes, "custom-catalog": CatalogItem };
