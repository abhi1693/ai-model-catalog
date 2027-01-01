import "./article.css";
import { Dialog } from "../../ui/organisms/dialog";
import type { Offering, Source } from "../../api/catalog";
import { ModelArticle } from "./model-article";
type Props = {
  model: Offering;
  sources: Source[];
  models: Offering[];
  choose: (id: string) => void;
  close: () => void;
};
export function ModelDialog(props: Props) {
  return (
    <Dialog
      titleId="model-title"
      onClose={props.close}
      scrollKey={props.model.upstream_id}
    >
      <ModelArticle {...props} />
    </Dialog>
  );
}
