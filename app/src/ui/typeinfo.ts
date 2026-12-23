// What each card type is, in the words of The Official Guide (version 2.1). Quoted, not reworded: page numbers are given
// so the text can be checked against the rulebook.
import type { CardType } from '../api';

export interface TypeInfo {
  kind: string;                         // "Entity" for Beasts, Warriors and Lords
  plural: string;
  lead: string;
  points: string[];
  weakTo?: CardType;                    // Weakness cycle (p.15): Beasts are weak to Warriors, Warriors to Lords, Lords to Beasts
  pages: string;
}

const ENTITY = "Entities are the creatures who fight for you! These cards will interact with each other on the field, executing exhilarating combos and will be responsible for destroying your opponent's Life Cards to win!";
const WEAKNESS = "Each Entity has a normal and weakened HP value. An Entity drops to its weakened HP when your opponent has enough Entities it's weak against, shown by Weakness Seals, and this applies as long as those Entities are in play.";

export const TYPE_INFO: Record<CardType, TypeInfo> = {
  BEAST: { kind: 'Entity', plural: 'Beasts', lead: 'Beasts excel in durability, boasting higher Health Points (HP).',
    points: [ENTITY, WEAKNESS], weakTo: 'WARRIOR', pages: 'Official Guide p.4, 15, 20' },
  WARRIOR: { kind: 'Entity', plural: 'Warriors', lead: 'Warriors specialize in raw power, with higher Attack Points (ATK).',
    points: [ENTITY, WEAKNESS], weakTo: 'LORD', pages: 'Official Guide p.4, 15, 20' },
  LORD: { kind: 'Entity', plural: 'Lords', lead: 'Lords focus on versatile Card Effects, and midrange HP and ATK.',
    points: [ENTITY, WEAKNESS], weakTo: 'BEAST', pages: 'Official Guide p.4, 15, 20' },
  SYMBIOTE: { kind: 'Attachment', plural: 'Symbiotes',
    lead: 'Symbiotes are special attachment cards that you can use to attach onto Entities and give them different stat boosts. This is called Mutating.',
    points: [
      'These cards are FREE to play anytime during your turn, however, some rarities have a limit to how many you can play per turn.',
      'A Symbiote always follows and copies the behavior of its host. If a mutated Entity is slayed, both it and its Symbiote go to the Graveyard.',
      'You may play any number of Common Symbiotes per turn, up to 2 Prime Symbiotes per turn, and only 1 Golden Symbiote per turn.',
      'You can only attach 3 Symbiotes to an Entity maximum.',
    ], pages: 'Official Guide p.5, 16' },
  RUNE: { kind: 'Ability', plural: 'Runes',
    lead: "Rune cards are powerful, game-changing abilities that can swing the battle in your favor, whether it's playing a card for free or wiping the board clean.",
    points: ["You can play Runes during your Main Phase as a Normal Summon, or during your opponent's turn as a Counter Summon."],
    pages: 'Official Guide p.5' },
  SPARR: { kind: 'Resource', plural: 'Sparr',
    lead: "Your cards don't hit the field for free! You'll need Sparr, your core resource! Stack it to summon your Entities and fire off powerful Runes to swing the battle your way!",
    points: [
      'On your Main Phase you may charge as many Sparr cards you have in your hand by placing each of them in your Charge Zone. Your total number of charged Sparr is your Sparr Level.',
      'Your Sparr Level determines which cards you can summon that turn.',
    ], pages: 'Official Guide p.5, 9' },
};

/** The type an Entity type is strong against: the one that is weak to it. */
export const strongAgainst = (t: CardType) => (Object.keys(TYPE_INFO) as CardType[]).find((k) => TYPE_INFO[k].weakTo === t);
