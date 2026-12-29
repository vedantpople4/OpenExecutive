import { motion } from 'motion/react'
import './AlignmentScoreMeter.css'

interface AlignmentScoreMeterProps {
  score: number | null // 0.0-1.0, or null when the agent gave no score
}

export function AlignmentScoreMeter({ score }: AlignmentScoreMeterProps) {
  if (score === null) {
    return (
      <span className="alignment-meter">
        <span className="alignment-meter__name">Alignment</span>
        <span className="alignment-meter__none">No score</span>
      </span>
    )
  }

  return (
    <span className="alignment-meter">
      <span className="alignment-meter__name">Alignment</span>
      <span className="alignment-meter__track" aria-hidden="true">
        {/* scaleX rather than width: a transform is what <MotionConfig reducedMotion="user">
            switches off, so this reads as a measurement being taken for everyone else and
            snaps straight to its value for anyone who asked the OS for less motion.
            Animating width would ignore that setting and thrash layout besides. */}
        <motion.span
          className="alignment-meter__fill"
          style={{ transformOrigin: 'left' }}
          initial={{ scaleX: 0 }}
          animate={{ scaleX: score }}
          transition={{ duration: 0.45, ease: 'easeOut' }}
        />
      </span>
      <span className="alignment-meter__label">{Math.round(score * 100)}%</span>
    </span>
  )
}
