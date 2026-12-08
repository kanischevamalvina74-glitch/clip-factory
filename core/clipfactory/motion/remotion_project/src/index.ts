// Проект Remotion для «Моушн» Clip Factory (свой код, не из сторонних наборов).
// Ядро копирует эту папку в <папка данных>/modules/node/remotion/project и рендерит
// композицию «Motion» с планом из plan.py в input props.
import { registerRoot } from "remotion";
import { RemotionRoot } from "./Root";

registerRoot(RemotionRoot);
