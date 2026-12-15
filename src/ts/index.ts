import DeckMap from './components/DeckMap';
import {ops} from './ops';

// window.dash_deckgl_map = {DeckMap, ops}: Dash finds the component here, and
// clientside callbacks use `dash_deckgl_map.ops`.
export {DeckMap, ops};
